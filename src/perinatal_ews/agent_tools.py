"""Read-only question-answering tools over the published state results, for AI assistants.

These functions read ``results/latest/latest.json`` (the file behind the explorer's state view) and
return plain dictionaries. ``perinatal_ews.mcp_server`` offers them to any assistant that speaks the
Model Context Protocol (MCP), so health department staff can ask, for example, "Which states are
flagged for late prenatal care this year, and how likely is the full year to be flagged?" from the
assistant they already use.

Every figure returned comes from the published file; nothing is recomputed or estimated here. Each
answer carries the period, retrieval date and source so the assistant can cite them.

Shares of births are given as percentages (``rate_pct``, with ``births`` as the denominator). Indicators
listed in the file's ``count_indicators`` (``model: count``, counts per population such as the teen birth
rate) are given per 1,000 population (``rate_per_1000``, with ``population`` and a ``rate_unit``), as the
explorer shows them.
"""
from __future__ import annotations

import json
import math
import re
import urllib.request
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from .config import core_indicators, load_config
from .pooling import STATE_NAMES

PUBLISHED_URL = "https://raw.githubusercontent.com/karantejpal12/perinatal-ews/main/results/latest/latest.json"
FLAGGED = ("alert", "watch")

LEVEL_MEANING = {
    "alert": "the rate is clearly higher than expected: a Benjamini-Hochberg q-value of 0.05 or less across all "
             "states, at least 10% above expected, and at least 20 events",
    "watch": "the rate is higher than expected but less certain: a z-score of 2 or more and at least 5% above expected",
    "stable": "the rate is in line with what the state's own recent years and the national trend suggest",
    "insufficient data": "too few births or events to judge",
}


class ToolError(ValueError):
    """A question the published results cannot answer (unknown state or indicator)."""


def load_results(source: str | Path | None = None) -> dict:
    """Load latest.json from a path or URL; by default the repository copy if present, else the published one."""
    if source is None:
        local = Path(__file__).resolve().parents[2] / "results" / "latest" / "latest.json"
        source = local if local.exists() else PUBLISHED_URL
    s = str(source)
    if s.startswith(("http://", "https://")):
        with urllib.request.urlopen(s, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    return json.loads(Path(s).read_text())


COUNT_RATE_UNIT = "per 1,000 population (the denominator is the population, not births)"


def _count_keys(results: dict | None) -> list[str]:
    """Indicators the results file lists as counts per population (absent in files without any)."""
    return list((results or {}).get("count_indicators") or [])


def _labels(results: dict | None = None) -> dict:
    """Indicators in the monthly state results: the original four (config.core_indicators), plus any
    count indicators the results file lists."""
    cfg = load_config()
    labels = {k: cfg["indicators"][k]["label"] for k in core_indicators(cfg)}
    for k in _count_keys(results):
        spec = cfg["indicators"].get(k) or {}
        labels.setdefault(k, spec.get("label") or k.replace("_", " ").capitalize())
    return labels


def _caveats() -> dict:
    """Reporting-quality caveats by indicator key (the ``caveat`` field of the indicator config)."""
    return {k: v["caveat"] for k, v in load_config()["indicators"].items() if v.get("caveat")}


def _caveats_for(keys) -> dict | None:
    """{label: caveat} for the given indicator keys that have one, or None if none do."""
    labels, cav = _labels(), _caveats()
    out = {labels.get(k, k): cav[k] for k in dict.fromkeys(keys) if k in cav}
    return out or None


def _indicator(name: str, results: dict | None = None) -> str:
    labels = _labels(results)
    key = name.strip().lower().replace(" ", "_").replace("-", "_")
    if key in labels:
        return key
    for k, lab in labels.items():
        if lab.lower() == name.strip().lower():
            return k
    raise ToolError(f"Unknown indicator '{name}'. Choose one of: " + ", ".join(f"{k} ({v})" for k, v in labels.items()))


def _state(results: dict, name: str) -> str:
    s = name.strip()
    if s.upper() in results["states_data"]:
        return s.upper()
    for abbr, full in STATE_NAMES.items():
        if full.lower() == s.lower() and abbr in results["states_data"]:
            return abbr
    raise ToolError(f"No results for state '{name}'. Use a two-letter code (e.g. GA) or a full state name.")


def _pct(x):
    return None if x is None else round(100 * x, 2)


def _per1000(x):
    return None if x is None else round(1000 * x, 3)


def _scale(results: dict, key: str):
    """(field suffix, converter, denominator name) for an indicator: 'pct' for shares of births,
    'per_1000' for counts per population."""
    if key in _count_keys(results):
        return "per_1000", _per1000, "population"
    return "pct", _pct, "births"


def _rates(results: dict, key: str, e: dict) -> dict:
    """Rate, expected rate and denominator of a year-so-far result, in the indicator's unit."""
    sfx, f, den = _scale(results, key)
    out = {f"rate_{sfx}": f(e["rate"]), f"expected_{sfx}": f(e["expected"]), "ratio_to_expected": e["rr"],
           den: e["births"]}
    if den == "population":
        out["rate_unit"] = COUNT_RATE_UNIT
    return out


def _backtest_band(results: dict, p) -> dict | None:
    """The backtest's calibration band containing chance `p` (as the explorer's outlookBand), or None."""
    cal = (results.get("outlook_backtest") or {}).get("calibration") or []
    if p is None or not math.isfinite(p):
        return None
    for b in cal:
        if p <= b["to"] and (p >= 0 if b["from"] <= 0 else p > b["from"]):
            return {"chance_band": [b["from"], b["to"]], "state_indicator_years": b["n"],
                    "flagged_in_full_year": b["flags"], "share_flagged": b["observed"]}
    return None


def _outlook(results: dict, key: str, o: dict) -> dict:
    sfx, f, _ = _scale(results, key)
    out = {f"projected_rate_{sfx}": f(o.get("proj")), f"range80_{sfx}": [f(o.get("lo")), f(o.get("hi"))],
           "chance_flagged": o.get("p_flag"), "chance_alert": o.get("p_alert")}
    band = _backtest_band(results, o.get("p_flag"))
    if band:
        out["backtest_at_similar_chance"] = band
    return out


def _source(results: dict) -> dict:
    return {"period": results["ytd_label"], "data_retrieved": results["updated"],
            "provisional_data": True, "sources": results["sources"]}


def data_status(results: dict) -> dict:
    """How current the results are, what they cover, and how many flags there are."""
    return {**_source(results),
            "latest_month_available": results["latest_month_available"],
            "latest_month_used": results["latest_month_available"] if not results["excluded_latest_month"] else
            "excluded (births below 97% of expected, so the month is likely incomplete)",
            "states": results["states"], "flags": results["counts"],
            "full_year_compared": results["full_year_provisional"], "final_years_used_as_history": results["final_years"],
            "indicators": _labels(results)}


def list_state_flags(results: dict, indicator: str | None = None, level: str = "flagged") -> dict:
    """States flagged this year so far, optionally for one indicator; level is 'flagged', 'alert' or 'watch'."""
    if level not in ("flagged", "alert", "watch"):
        raise ToolError("level must be 'flagged', 'alert' or 'watch'")
    want = FLAGGED if level == "flagged" else (level,)
    ind = _indicator(indicator, results) if indicator else None
    labels = _labels(results)
    rows = []
    for st, v in results["states_data"].items():
        for k, e in v["ind"].items():
            if (ind is None or k == ind) and e["level"] in want:
                o = e.get("outlook") or {}
                rows.append({"state": st, "state_name": STATE_NAMES.get(st, st), "indicator": labels.get(k, k),
                             "level": e["level"], **_rates(results, k, e),
                             "chance_full_year_flagged": o.get("p_flag")})
    rows.sort(key=lambda r: (r["level"] != "alert", -(r["ratio_to_expected"] or 0)))
    out = {**_source(results), "count": len(rows), "flags": rows,
           "note": "A flag is a statistical signal for follow-up, not proof of a real change in health."}
    keys = {lab: k for k, lab in labels.items()}
    cav = _caveats_for(keys.get(r["indicator"], r["indicator"]) for r in rows)
    if cav:
        out["reporting_caveats"] = cav
    return out


def get_state(results: dict, state: str) -> dict:
    """All indicators for one state this year so far, with last full year and the full-year outlook."""
    st = _state(results, state)
    labels, caveats = _labels(results), _caveats()
    out = {}
    for k, e in results["states_data"][st]["ind"].items():
        o = e.get("outlook") or {}
        sfx, f, _ = _scale(results, k)
        out[labels.get(k, k)] = {
            "level": e["level"], **_rates(results, k, e),
            f"full_year_{results['full_year_provisional']}": {"level": e.get("full_year_level"),
                                                              f"rate_{sfx}": f(e.get("full_year_rate"))},
            "outlook_full_year": _outlook(results, k, o) if o else None}
        if k in caveats:
            out[labels.get(k, k)]["reporting_caveat"] = caveats[k]
    return {**_source(results), "state": st, "state_name": STATE_NAMES.get(st, st), "indicators": out}


def explain_state_flag(results: dict, state: str, indicator: str) -> dict:
    """What a state's result for one indicator means, how sure it is, and follow-up checks to consider."""
    st = _state(results, state)
    ind = _indicator(indicator, results)
    e = results["states_data"][st]["ind"].get(ind)
    if e is None:
        raise ToolError(f"No {ind} result for {st}.")
    o = e.get("outlook") or {}
    fy = results["full_year_provisional"]
    sfx, f, _ = _scale(results, ind)
    race = [{"group": r["report"], f"rate_{sfx}": f(r["rate"]), f"earlier_years_{sfx}": f(r["ref"]),
             "ratio": r["rr"], "change": r["change"]}
            for r in results["states_data"][st].get("race", {}).get(ind, [])
            if r["status"] == "reliable" and r["change"] != "not compared"]
    checks = [
        "Check whether the same indicator moved in neighbouring states (list_state_flags for this indicator).",
        f"Compare with the full year {fy}: a change already present then is less likely to be a data artefact.",
        "Ask vital records whether birth-certificate reporting, coding or completeness of this item changed "
        "(for example a new form, software or facility reporting practice).",
        "Provisional counts can be revised; recheck after the next monthly update before acting on a single month.",
    ]
    if race:
        checks.insert(1, "Look at which groups by mother's race moved (see by_mothers_race): a change concentrated in "
                         "one group points to different follow-up than a state-wide shift.")
    return {
        **_source(results), "state": st, "state_name": STATE_NAMES.get(st, st), "indicator": _labels(results)[ind],
        "level": e["level"], "level_means": LEVEL_MEANING.get(e["level"]),
        **_rates(results, ind, e),
        "expected_is": "the state's own rate in the same months of recent years, adjusted for the change across all states",
        f"full_year_{fy}": {"level": e.get("full_year_level"), f"rate_{sfx}": f(e.get("full_year_rate"))},
        "outlook_full_year": {**_outlook(results, ind, o),
                              "track_record": outlook_track_record(results)["summary"]} if o else None,
        "by_mothers_race": race,
        "reporting_caveat": _caveats().get(ind),
        "does_not_mean": ["It does not show a cause.", "It says nothing about any individual's risk.",
                          "It can reflect changes in how births are recorded rather than in health."],
        "suggested_follow_up": checks,
    }


def outlook_track_record(results: dict) -> dict:
    """How well the full-year outlook performed when tested on past years."""
    b = results.get("outlook_backtest") or {}
    if not b:
        return {"summary": None}
    o = b.get("outlook", {})
    summary = (f"Tested on {b['years'][0]}-{b['years'][-1]} using only the months known at this point of each year: "
               f"AUROC {o.get('auroc'):.2f}, Brier score {o.get('brier'):.3f}; 80% ranges contained the actual full-year "
               f"rate {int(100 * b['interval80_coverage'] + 0.5)}% of the time.")       # half up, as in the explorer
    return {"summary": summary, "details": b}


# ---- 2024 county results (results/2024/explorer.json), as in the explorer's Ask AI tab -------------------
#
# These are ports of the explorer's tools in js/ews-tools.js and return the same output for the same input
# (tests/test_agent_tools.py runs both on the published file). As there, county rates are fractions of births
# (0.0587 is 5.87%), except count indicators, which are given per 1,000 population with a ``rate_unit``.

PUBLISHED_COUNTY_URL = "https://raw.githubusercontent.com/karantejpal12/perinatal-ews/main/results/2024/explorer.json"
LIST_FILTERS = ("flagged", "alert", "subgroup_flag", "high_next_year_risk", "stable_but_high_risk",
                "need_and_access", "higher_than_similar", "unusual_data", "persistent_burden")
_COUNTY_STATES = set(STATE_NAMES) | {"PR"}          # as the explorer's list, which includes Puerto Rico
_STATUS_ORDER = {"alert": 0, "watch": 1, "stable": 2}  # 'insufficient data' sorts after these


def load_county_results(source: str | Path | None = None) -> dict:
    """Load the 2024 county results (explorer.json) from a path or URL; by default the repository copy if
    present, else the published one."""
    if source is None:
        local = Path(__file__).resolve().parents[2] / "results" / "2024" / "explorer.json"
        source = local if local.exists() else PUBLISHED_COUNTY_URL
    return load_results(source)


def _js_round(x: float) -> float:
    """Math.round: halves round up, as in the explorer."""
    return float(math.floor(x + 0.5))


def _county_rate(D: dict, k: str, x):
    """A county rate as the explorer's tools give it: per 1,000 population for count indicators."""
    return x if x is None or k not in _count_keys(D) else _js_round(x * 1e6) / 1e3


def _county_caveats(D: dict, keys) -> dict | None:
    cav = _caveats()
    out = {D["indicators"].get(k, k): cav[k] for k in dict.fromkeys(keys) if k in cav}
    return out or None


def search_counties(D: dict, query: str) -> list[dict]:
    """Counties whose name contains `query` (optionally "name, ST"), at most 15, with their FIPS codes."""
    s = str(query or "").lower().replace(" county", "").replace(" parish", "").strip()
    parts = [x.strip() for x in s.split(",")]
    n = parts[0]
    st = parts[1] if len(parts) > 1 else ""
    hits = [c for c in D["counties"] if n in c["name"].lower() and (not st or c["state"].lower() == st)]
    return [{"fips": c["id"], "county": c["name"], "state": c["state"]} for c in hits[:15]]


def _flagged(e) -> bool:
    return bool(e) and e.get("level") in FLAGGED


def _sub_flagged(e) -> bool:
    return any(sd.get("level") in FLAGGED for sd in ((e or {}).get("subgroups") or {}).values())


def list_counties(D: dict, filter: str = "flagged", state: str | None = None, indicator: str | None = None,
                  limit: int | None = 25) -> dict:
    """County-indicator results matching `filter` (one of LIST_FILTERS), optionally in one state and for one
    indicator key; at most `limit` rows (default 25, at most 100), sorted as in the explorer."""
    lim = min(int(limit or 25), 100)
    f = filter or "flagged"
    st = str(state).upper() if state else None
    if f not in LIST_FILTERS:
        raise ToolError(f'Unknown filter "{filter}". Use one of: {", ".join(LIST_FILTERS)}.')
    if indicator and indicator not in D["indicators"]:
        raise ToolError(f'Unknown indicator "{indicator}". Use one of: {", ".join(D["indicators"])}.')
    if st and st not in _COUNTY_STATES:
        raise ToolError(f'Unknown state "{state}". Use a two-letter state code.')
    rows = []
    for c in D["counties"]:
        if st and c["state"] != st:
            continue
        for k, e in c["ind"].items():
            if indicator and k != indicator:
                continue
            risk = e.get("risk") or 0
            ok = {"alert": lambda: e.get("level") == "alert",
                  "flagged": lambda: _flagged(e),
                  "subgroup_flag": lambda: _sub_flagged(e),
                  "high_next_year_risk": lambda: risk >= 0.3,
                  "stable_but_high_risk": lambda: e.get("level") == "stable" and risk >= 0.25,
                  "need_and_access": lambda: bool(c.get("need")) and (_flagged(e) or _sub_flagged(e) or risk >= 0.3),
                  "higher_than_similar": lambda: bool(e.get("similar") and "higher" in e["similar"].get("verdict", "")),
                  "unusual_data": lambda: bool(c.get("unusual")),
                  "persistent_burden": lambda: bool(e.get("persistent") and e["persistent"].get("status") == "persistent"),
                  }[f]()
            if ok:
                sim, need, per = e.get("similar"), c.get("need"), e.get("persistent")
                rows.append({"key": k, "county": c["name"], "state": c["state"], "fips": c["id"],
                             "indicator": D["indicators"].get(k, k), "status": e.get("level"),
                             "rate": e.get("rate"), "expected_rate": e.get("expected"),
                             "observed_vs_expected": e.get("rr"), "next_year_risk": e.get("risk"),
                             "similar_counties_rate": sim.get("expected") if sim else None,
                             "need_priority": need.get("priority") if need else None,
                             "years_in_highest_fifth": per.get("years_worst") if per else None})
    if f == "persistent_burden":
        rows.sort(key=lambda r: (-r["years_in_highest_fifth"], -(r["rate"] or 0)))
    elif "risk" in f:
        rows.sort(key=lambda r: -(r["next_year_risk"] or 0))
    else:
        rows.sort(key=lambda r: (_STATUS_ORDER.get(r["status"], 3), -(r["observed_vs_expected"] or 0)))
    counts = _count_keys(D)
    shown = []
    for r in rows[:lim]:
        k = r.pop("key")
        if k in counts:
            for fld in ("rate", "expected_rate", "similar_counties_rate"):
                r[fld] = _county_rate(D, k, r[fld])
            r["rate_unit"] = COUNT_RATE_UNIT
        shown.append(r)
    out = {"total_matching": len(rows), "showing": len(shown), "rows": shown}
    if st and not any(c["state"] == st for c in D["counties"]):
        out["note"] = (f"No county in {STATE_NAMES.get(st, 'Puerto Rico' if st == 'PR' else st)} is scored: only "
                       "counties with 100,000+ residents are identified in the public data.")
    labels = {r["indicator"] for r in shown}
    cav = _county_caveats(D, [k for k in D["indicators"] if D["indicators"][k] in labels])
    if cav:
        out["reporting_caveats"] = cav
    return out


# ---- get_county: one county's full record and plain-language brief (the explorer's countyRecord and
# countyBrief). Fields the file lacks are left out, as JSON.stringify leaves out undefined values there.

_ABSENT = object()
COUNTY_NOT_FOUND = "County not found. Use search_counties. Only counties with 100,000+ residents are included."


def _js_truthy(x) -> bool:
    """JavaScript truthiness: empty objects and lists are true, unlike in Python."""
    return not (x is None or x is _ABSENT or x is False or x == "" or
                (isinstance(x, (int, float)) and not isinstance(x, bool) and (x == 0 or x != x)))


def _or_none(x):
    return x if _js_truthy(x) else None


def _present(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not _ABSENT}


def _to_fixed(x: float, d: int) -> str:
    """Number.prototype.toFixed: the exact binary value rounded, ties away from zero for these positive rates."""
    return str(Decimal(x).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))


def _pct_text(x, d: int = 1) -> str:
    return "not available" if x is None else _to_fixed(100 * x, d) + "%"


def _format_rate(D: dict, k: str, x, d: int = 1) -> str:
    """A rate as the explorer shows it: per 1,000 for count indicators, otherwise a percentage of births."""
    if x is None:
        return _pct_text(x, d)
    return f"{_to_fixed(1000 * x, d)} per 1,000" if k in _count_keys(D) else _pct_text(x, d)


def _lower_label(t: str) -> str:
    return re.sub(r"^[A-Z](?![A-Z])", lambda m: m.group().lower(), str(t))


def find_county(D: dict, q) -> dict | None:
    """A county by 5-digit FIPS code or name ("Hampden, MA", "Hampden County, MA"), as the explorer's findCounty:
    None unless exactly one county matches."""
    if not q:
        return None
    s = str(q).strip().lower()
    if re.fullmatch(r"\d{5}", s):
        return next((c for c in D["counties"] if c["id"] == s), None)
    exact = [c for c in D["counties"] if f"{c['name']}, {c['state']}".lower() == s]
    if exact:
        return exact[0]

    def norm(t):
        t = re.sub(r"\b(county|parish|borough|city and borough|census area)\b", "", t.lower())
        return re.sub(r"\s+", " ", t).replace(" ,", ",").strip()
    qn = norm(s)
    hits = [c for c in D["counties"] if norm(f"{c['name']}, {c['state']}") == qn]
    if len(hits) == 1:
        return hits[0]
    part = [c for c in D["counties"] if qn in norm(f"{c['name']}, {c['state']}")]
    return part[0] if len(part) == 1 else None


def _scale_rates(D: dict, k: str, o, fields):
    if not _js_truthy(o) or k not in _count_keys(D):
        return o
    r = dict(o)
    for f in fields:
        if f in r:
            r[f] = _county_rate(D, k, r[f])
    return {**r, "rate_unit": COUNT_RATE_UNIT}


def _persistent_record(D: dict, p: dict) -> dict:
    P = D["persistent"]
    return _present({
        "status": p.get("status", _ABSENT), "years_in_highest_fifth": p.get("years_worst", _ABSENT),
        "years_ranked": p.get("years_ranked", _ABSENT), "which_years": p.get("worst_years", _ABSENT),
        "window": f"{P['window_start']}-{P['window_end']}",
        "rule": f"{P['min_years']} or more of the years in the highest fifth of the {len(D['counties'])} scored "
                "counties = persistent",
        "reliable": p.get("reliable", _ABSENT)})


def _statewide(D: dict, c: dict, k: str) -> bool:
    return any(p["state"] == c["state"] and p["indicator"] == k for p in (D.get("state_patterns") or []))


def county_record(D: dict, c: dict) -> dict:
    """Every result for one county (the explorer's countyRecord)."""
    counts = _count_keys(D)
    cav = _caveats()
    ind = {}
    for k, e in c["ind"].items():
        lab = D["indicators"].get(k, k)
        trend = e.get("trend") or []
        subs = e.get("subgroups", _ABSENT)
        if _js_truthy(subs) and k in counts:
            subs = {g: _scale_rates(D, k, sd, ["rate", "expected"]) for g, sd in subs.items()}
        den = ({"population": e.get("births", _ABSENT), "rate_unit": COUNT_RATE_UNIT} if k in counts
               else {"births": e.get("births", _ABSENT)})
        r = lambda key: _county_rate(D, k, e[key]) if key in e else _ABSENT     # noqa: E731
        rec = {
            "status_2024": e.get("level", _ABSENT), "rate": r("rate"), "expected_rate": r("expected"),
            "observed_vs_expected": e.get("rr", _ABSENT), **den, "excess_cases": e.get("excess", _ABSENT),
            "elevated_previous_year": e.get("sustained", _ABSENT), "subgroups": subs,
            "next_year_risk_of_flag": e.get("risk"), "forecast_main_factors": _or_none(e.get("factors")),
            "compared_with_similar_counties": _or_none(_scale_rates(D, k, e.get("similar"),
                                                                    ["rate", "expected", "low", "high"])),
            "statewide_pattern": _statewide(D, c, k),
            "rates_by_year": {str(y): _county_rate(D, k, trend[i]) for i, y in enumerate(D["years"]) if i < len(trend)},
        }
        rec = _present(rec)
        if k in cav:
            rec["reporting_caveat"] = cav[k]
        if _js_truthy(e.get("persistent")) and _js_truthy(D.get("persistent")):
            rec["persistent_burden"] = _persistent_record(D, e["persistent"])
        ind[lab] = rec
    t = c.get("type")
    types = D.get("types") or {}          # keyed by the type as text, as JavaScript objects are
    return {"fips": c["id"], "county": c["name"], "state": c["state"], "data_year": D["year"],
            "forecast_year": D["forecast_year"], "indicators": ind, "county_context": _or_none(c.get("ctx")),
            "context_median_of_scored_counties": _or_none(D.get("context_median")),
            "need_and_access": _or_none(c.get("need")),
            "county_type": ({"type": t, "description": types[str(t)]["description"] if _js_truthy(types.get(str(t))) else None}
                            if _js_truthy(t) else None),
            "unusual_data_this_year": _or_none(c.get("unusual"))}


def county_brief(D: dict, c: dict) -> str:
    """A plain-language summary of one county, written by fixed rules (the explorer's countyBrief)."""
    lab = lambda k: _lower_label(D["indicators"].get(k, k))     # noqa: E731
    fr = lambda k, x: _format_rate(D, k, x)                      # noqa: E731
    items = list(c["ind"].items())
    parts = []
    flags = [(k, e) for k, e in items if _flagged(e)]
    if flags:
        parts.append(f"In {D['year']}, {c['name']}, {c['state']} was flagged for " + "; ".join(
            f"{lab(k)} ({e['level']}: {fr(k, e.get('rate'))} against {fr(k, e.get('expected'))} expected)"
            for k, e in flags) + ".")
    else:
        parts.append(f"In {D['year']}, {c['name']}, {c['state']} had no county-wide flags on the {len(items)} "
                     "indicators scored.")
    subs = [f"{lab(k)} among {s.lower()} births ({sd['level']}, {fr(k, sd.get('rate'))})"
            for k, e in items for s, sd in (e.get("subgroups") or {}).items() if sd.get("level") in FLAGGED]
    if subs:
        parts.append(f"Within payer groups: {'; '.join(subs)}.")
    sw = [k for k, _ in items if _statewide(D, c, k)]
    if sw:
        parts.append(f"Many {c['state']} counties were flagged for {' and '.join(lab(k) for k in sw)}, so the change "
                     "may be state-wide or reflect how the state records it.")
    risky = sorted([(k, e) for k, e in items if (e.get("risk") or 0) >= 0.3], key=lambda x: -x[1]["risk"])
    if risky:
        parts.append(f"The forecast gives a {_pct_text(risky[0][1]['risk'], 0)} chance of a {D['forecast_year']} flag "
                     f"for {lab(risky[0][0])}.")
    hi = [(k, e) for k, e in items if _js_truthy(e.get("similar")) and "higher" in str(e["similar"].get("verdict"))]
    if hi:
        parts.append("Compared with counties in similar conditions, " + "; ".join(
            f"{lab(k)} is higher ({fr(k, e['similar'].get('rate'))} vs {fr(k, e['similar'].get('expected'))})"
            for k, e in hi) + ".")
    P = D.get("persistent")
    pers = ([(k, e) for k, e in items if _js_truthy(e.get("persistent")) and e["persistent"].get("status") == "persistent"]
            if _js_truthy(P) else [])
    if pers:
        many = len(pers) > 1
        when = "most years" if many else f"{pers[0][1]['persistent']['years_worst']} of {pers[0][1]['persistent']['years_ranked']} years"
        what = ", ".join(lab(k) + (f" ({e['persistent']['years_worst']} of {e['persistent']['years_ranked']})" if many else "")
                         for k, e in pers)
        parts.append(f"Separately from change flags, its rate was among the highest fifth of the {len(D['counties'])} "
                     f"scored counties in {when} of {P['window_start']}–{P['window_end']} for {what}; this is a "
                     "persistently high level, not a recent change.")
    need = c.get("need")
    if _js_truthy(need):
        parts.append(f"Need and access ({'high priority' if need.get('priority') == 'high' else 'for review'}): "
                     f"{need.get('reasons')}.")
    if _js_truthy(c.get("unusual")):
        parts.append(f"The machine-learning data check found this county's {D['year']} record unusual ({c['unusual']}); "
                     "confirm the data before acting on its flags.")
    parts.append("These are statistical flags for local follow-up, not confirmed problems.")
    return " ".join(parts)


def get_county(D: dict, fips: str) -> dict:
    """All 2024 results for one county (FIPS code or "name, ST") with its plain-language brief, as the
    explorer's get_county tool."""
    c = find_county(D, fips)
    if c is None:
        raise ToolError(COUNTY_NOT_FOUND)
    return {**county_record(D, c), "plain_language_brief": county_brief(D, c)}
