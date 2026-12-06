"""Build the compact JSON used by the interactive web app (app.html).

    python scripts/build_explorer_data.py --tidy data/raw/cdc_wonder_natality_county_2016_2024_tidy.csv \
        --results results/2024 --out results/2024/explorer.json

Only rates whose numerator is 10 or more are included, so no count or rate based
on 9 or fewer events is published (NCHS data use restrictions). The output's shape is
described in docs/explorer.schema.json and checked by tests/test_explorer_schema.py.
With --state-race it also writes state_race.json (docs/state_race.schema.json,
tests/test_state_race_schema.py).
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import pandas as pd

from perinatal_ews.config import core_indicators, load_config
from perinatal_ews.detect import indicator_model


def _r(x, nd=4):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) or pd.isna(x) else round(float(x), nd)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tidy", required=True)
    ap.add_argument("--results", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--context", default=None, help="data/context/county_context.csv")
    ap.add_argument("--state-race", default=None, nargs="+",
                    help="folder(s) with pooled_estimates.csv and pooled_comparison.csv (perinatal-ews pooled): "
                         "by mother's race and, if a second folder is given, by Hispanic origin and payer")
    ap.add_argument("--config", default=None, help="indicator config (default: the packaged one)")
    a = ap.parse_args()
    res = Path(a.results)
    cfg = load_config(a.config)

    tidy = pd.read_csv(a.tidy, dtype={"geo_id": str})
    det = pd.read_csv(res / "detections.csv", dtype={"geo_id": str})
    fc = pd.read_csv(res / "forecast_scores.csv", dtype={"geo_id": str}) if (res / "forecast_scores.csv").exists() else None
    states = pd.read_csv(res / "state_patterns.csv") if (res / "state_patterns.csv").exists() else pd.DataFrame()
    bench = (pd.read_csv(res / "context_benchmark.csv", dtype={"geo_id": str}).set_index(["geo_id", "indicator"])
             if (res / "context_benchmark.csv").exists() else None)
    na = (pd.read_csv(res / "need_access.csv", dtype={"geo_id": str}).set_index("geo_id")
          if (res / "need_access.csv").exists() else None)
    ctx = (pd.read_csv(a.context, dtype={"geo_id": str}).set_index("geo_id") if a.context else None)
    typ = (pd.read_csv(res / "county_typology.csv", dtype={"geo_id": str}).set_index("geo_id")
           if (res / "county_typology.csv").exists() else None)
    anom = (pd.read_csv(res / "data_anomalies.csv", dtype={"geo_id": str})
            if (res / "data_anomalies.csv").exists() else None)
    pb = (pd.read_csv(res / "persistent_burden.csv", dtype={"geo_id": str, "worst_quintile_years": str})
          .query("subgroup == 'All'").set_index(["geo_id", "indicator"])
          if (res / "persistent_burden.csv").exists() else None)
    year = int(det["year"].max())
    years = sorted(int(y) for y in tidy["year"].unique())

    t = tidy[(tidy["subgroup"] == "All") & (tidy["numerator"] >= 10)].copy()
    t["rate"] = t["numerator"] / t["denominator"]
    rates = {(r.geo_id, r.indicator, int(r.year)): r.rate for r in t.itertuples()}
    births_n = {(r.geo_id, r.indicator, int(r.year)): int(r.denominator) for r in t.itertuples()}

    counties = (tidy[["geo_id", "geo_name", "state"]].drop_duplicates("geo_id").sort_values(["state", "geo_name"]))
    # Config order: the original four first, then the added measures (`set: more`), if scored.
    scored = set(det["indicator"])
    indicators = [k for k in cfg["indicators"] if k in scored]
    core = [k for k in core_indicators(cfg) if k in scored]
    # Counts per population (`model: count`, e.g. teen births): shown per 1,000 population, not as a % of births.
    count_inds = [k for k in indicators if indicator_model(cfg["indicators"][k]) == "count"]
    tot = det[det["subgroup"] == "All"].set_index(["geo_id", "indicator"])
    sub = det[det["subgroup"] != "All"].set_index(["geo_id", "indicator", "subgroup"])
    risk = fc.set_index(["geo_id", "indicator"])["risk"] if fc is not None else None
    factors = (fc.set_index(["geo_id", "indicator"])["top_factors"]
               if fc is not None and "top_factors" in fc.columns else None)
    CTX_FIELDS = {
        "overdose_rate_2024": "Drug overdose deaths per 100,000 (2024)",
        "preg_moud_medicaid_facilities": "Opioid treatment facilities for pregnant/postpartum patients taking Medicaid",
        "moud_facilities": "Facilities offering medications for opioid use disorder",
        "ld_hospitals": "Hospitals with labour and delivery care",
        "bphigh": "Adults with high blood pressure (%)",
        "obesity": "Adults with obesity (%)",
        "access2": "Uninsured adults 18-64 (%)",
        "acs_pov150": "Residents below 150% of poverty (%)",
    }
    ctx_ids = set(counties["geo_id"])
    peers = _nearest_peers(ctx, sorted(ctx_ids)) if ctx is not None else {}
    ctx_median = ({k: _r(ctx.loc[ctx.index.isin(ctx_ids), k].median(), 2) for k in CTX_FIELDS if k in ctx.columns}
                  if ctx is not None else {})

    out_c = []
    for c in counties.itertuples():
        ind = {}
        for k in indicators:
            if (c.geo_id, k) not in tot.index:
                continue
            d = tot.loc[(c.geo_id, k)]
            entry = {
                "trend": [_r(rates.get((c.geo_id, k, y))) for y in years],
                # Births behind each year's rate, for the 95% interval drawn around each point.
                "trend_n": [births_n.get((c.geo_id, k, y)) for y in years],
                "level": d["level"],
                "rate": _r(d["rate"]) if d["observed"] >= 10 else None,
                "expected": _r(d["expected_rate"]),
                "rr": _r(d["relative_risk"], 3) if d["observed"] >= 10 else None,
                "births": None if pd.isna(d["births"]) else int(d["births"]),
                "sustained": bool(d["sustained"]),
                "excess": None if pd.isna(d["excess_cases"]) or d["observed"] < 10 else int(round(d["excess_cases"])),
            }
            subs = {}
            for s in ("Medicaid", "Private insurance"):
                if (c.geo_id, k, s) in sub.index:
                    sd = sub.loc[(c.geo_id, k, s)]
                    ok = sd["observed"] >= 10
                    subs[s] = {"level": sd["level"], "rate": _r(sd["rate"]) if ok else None,
                               "expected": _r(sd["expected_rate"])}
            entry["subgroups"] = subs
            if risk is not None and (c.geo_id, k) in risk.index:
                entry["risk"] = _r(risk.loc[(c.geo_id, k)], 3)
                f = factors.loc[(c.geo_id, k)] if factors is not None else None
                if isinstance(f, str) and f:
                    entry["factors"] = f
            if bench is not None and (c.geo_id, k) in bench.index:
                b = bench.loc[(c.geo_id, k)]
                entry["similar"] = {"rate": _r(b["observed_rate"]), "expected": _r(b["context_expected_rate"]),
                                    "low": _r(b.get("similar_range_low")), "high": _r(b.get("similar_range_high")),
                                    "verdict": b["compared_with_similar"]}
            if pb is not None and (c.geo_id, k) in pb.index:
                p = pb.loc[(c.geo_id, k)]
                yrs = str(p["worst_quintile_years"]) if pd.notna(p["worst_quintile_years"]) else ""
                entry["persistent"] = {"status": p["status"], "years_worst": int(p["years_in_worst_quintile"]),
                                       "years_ranked": int(p["years_ranked"]),
                                       "worst_years": [int(y) for y in yrs.split(",") if y.strip()],
                                       "reliable": bool(p["reliable"])}
            ind[k] = entry
        rec = {"id": c.geo_id, "name": c.geo_name, "state": c.state, "ind": ind}
        if ctx is not None and c.geo_id in ctx.index:
            row = ctx.loc[c.geo_id]
            rec["ctx"] = {k: (_r(row[k], 1) if pd.notna(row[k]) else None) for k in CTX_FIELDS if k in ctx.columns}
            # births: the largest births denominator; a count indicator's denominator is a population.
            births = max(((e.get("births") or 0) for k, e in ind.items() if k not in count_inds), default=0)
            rec["births"] = births or None
        if c.geo_id in peers:
            rec["peers"] = peers[c.geo_id]
        if typ is not None and c.geo_id in typ.index:
            rec["type"] = int(typ.at[c.geo_id, "type"])
        if anom is not None:
            an = anom[(anom["geo_id"] == c.geo_id) & (anom["year"] == year)]
            if len(an):
                rec["unusual"] = str(an["why_unusual"].iloc[0]) if isinstance(an["why_unusual"].iloc[0], str) else "unusual combination of values"
        if na is not None and c.geo_id in na.index:
            n = na.loc[c.geo_id]
            rec["need"] = {"priority": n["priority"], "reasons": n["context_reasons"]}
        out_c.append(rec)

    payload = {
        "year": year,
        "forecast_year": year + 1,
        "years": years,
        "indicators": {k: cfg["indicators"][k]["label"] for k in indicators},
        # "core": the four early-warning indicators that every other result (forecast, county types,
        # need and access) was built and validated on; "more": the added maternal and child health measures.
        "indicator_sets": {"core": core, "more": [k for k in indicators if k not in core]},
        "indicator_descriptions": {k: cfg["indicators"][k]["description"] for k in indicators},
        **({"count_indicators": count_inds} if count_inds else {}),
        "source": "CDC WONDER Natality, 2016-2024 expanded (NCHS). Rates based on fewer than 10 events are not shown.",
        "state_patterns": [
            {"indicator": r.indicator, "state": r.state, "flagged": int(r.flagged), "counties": int(r.counties),
             "rate_before": _r(r.state_rate_baseline), "rate_now": _r(r.state_rate_current)}
            for r in states.itertuples()
        ],
        "counties": out_c,
        "context_fields": CTX_FIELDS if ctx is not None else {},
        "context_median": ctx_median,
        "context_source": ("County context: CDC PLACES 2025 (BRFSS 2023) and ACS 2017-2021 measures; CDC VSRR provisional "
                           "drug overdose deaths; SAMHSA FindTreatment.gov facility listings (Oct 2026); CMS Maternal "
                           "Health - Hospital (Maternal Morbidity Structural Measure)."),
    }
    if ctx is not None:
        payload["similar_measures"] = list(SIMILAR_MEASURES.values())
    if pb is not None:
        payload["persistent"] = {
            "window_start": int(pb["window_start"].min()), "window_end": int(pb["window_end"].max()),
            "min_years": 3,
            "persistent_counties": {k: int(((pb.index.get_level_values("indicator") == k)
                                            & (pb["status"] == "persistent")).sum()) for k in indicators},
        }
    if (res / "typology_summary.csv").exists():
        ts = pd.read_csv(res / "typology_summary.csv")
        payload["types"] = {int(r.type): {"counties": int(r.counties), "description": r.description} for r in ts.itertuples()}
        tq = json.loads((res / "typology_quality.json").read_text())
        payload["types_quality"] = {k: tq[k] for k in ("k", "silhouette", "bootstrap_ari_median")}
    if (res / "forecast_metrics.csv").exists():
        m = pd.read_csv(res / "forecast_metrics.csv")
        payload["forecast_metrics"] = [{"model": r.model, "auroc": _r(r.auroc, 3), "auprc": _r(r.auprc, 3),
                                        "brier": _r(r.brier, 3), "selected": bool(r.selected),
                                        "outcome_years": str(r.outcome_years)} for r in m.itertuples()]
    if (res / "context_benchmark_quality.csv").exists():
        q = pd.read_csv(res / "context_benchmark_quality.csv")
        payload["benchmark_quality"] = [{"indicator": r.indicator, "r2_context_model": _r(r.r2_context_model, 2),
                                         "r2_state_average": _r(r.r2_state_average, 2)} for r in q.itertuples()]
    if bench is not None and (res / "context_benchmark_quality.csv").exists():
        payload["benchmark_years"] = str(pd.read_csv(res / "context_benchmark_quality.csv")["years_pooled"].iloc[0])
    Path(a.out).write_text(json.dumps(payload, separators=(",", ":")))
    if a.state_race:
        _state_race([Path(f) for f in a.state_race], Path(a.out).with_name("state_race.json"),
                    [k for k, spec in cfg["indicators"].items() if indicator_model(spec) == "count"])
    print(f"wrote {a.out}: {len(out_c)} counties, {Path(a.out).stat().st_size / 1024:.0f} KB")


# The measures the similar-county model uses (perinatal_ews.context.BENCHMARK_COLUMNS).
from perinatal_ews.context import BENCHMARK_COLUMNS as SIMILAR_MEASURES  # noqa: E402


def _nearest_peers(ctx: pd.DataFrame, ids: list[str], k: int = 5) -> dict[str, list[str]]:
    """The k scored counties closest to each one on the similar-county measures.

    Measures are standardised across the scored counties (missing values set to the median)
    and compared by Euclidean distance. This is for orientation only: the similar-county
    expected rate comes from a model fitted on all other counties, not from these k.
    """
    cols = [c for c in SIMILAR_MEASURES if c in ctx.columns]
    x = ctx.reindex(ids)[cols].astype(float)
    x = x.fillna(x.median())
    sd = x.std(ddof=0).replace(0, 1.0)
    z = ((x - x.mean()) / sd).to_numpy()
    out = {}
    for i, g in enumerate(ids):
        d = ((z - z[i]) ** 2).sum(axis=1)
        d[i] = float("inf")
        out[g] = [ids[j] for j in d.argsort()[:k]]
    return out


def _state_race(folders: list[Path] | Path, out: Path, count_indicators=()) -> None:
    """Latest pooled window by state, group and indicator, with the change from the previous window.

    A group with no estimate in a previous window (the data cover fewer than two windows) is marked
    "not compared (no earlier window)" when its latest estimate is reliable.

    Groups are mother's race (no prefix), and from the second folder on, "Hispanic origin: ..." and
    "Payer: ..." groups (scripts/fetch_wonder_more.js). Every folder must use the same windows.
    Indicators in `count_indicators` (``model: count``, counts per population) that appear in the
    results are listed under ``count_indicators`` so the explorer shows them per 1,000 population;
    the key is absent when there are none, so files without such indicators are unchanged.
    """
    folders = [Path(folders)] if isinstance(folders, (str, Path)) else [Path(f) for f in folders]
    p = pd.concat([pd.read_csv(f / "pooled_estimates.csv") for f in folders], ignore_index=True)
    c = pd.concat([pd.read_csv(f / "pooled_comparison.csv") for f in folders], ignore_index=True)
    p = p.drop_duplicates(["state", "indicator", "subgroup", "window"], keep="first")
    c = c.drop_duplicates(["state", "indicator", "subgroup"], keep="first")
    last = p["window_end"].max()
    p = p[p["window_end"] == last]
    c = c.set_index(["state", "indicator", "subgroup"])
    states = {}
    for r in p.itertuples():
        ok = r.status == "reliable"
        rec = {"g": r.subgroup, "rate": _r(r.rate) if ok else None, "lo": _r(r.ci_low) if ok else None,
               "hi": _r(r.ci_high) if ok else None, "n": int(r.numerator) if ok else None,
               "births": int(r.denominator) if ok and pd.notna(r.denominator) else None,
               "status": r.status, "report": r.report_as, "years": str(r.years_used) if pd.notna(r.years_used) else "",
               "combined": bool(isinstance(r.combined_from, str) and r.combined_from)}
        k = (r.state, r.indicator, r.subgroup)
        if k in c.index:
            x = c.loc[k]
            rec["change"] = x["change"]
            if x["change"] in ("higher", "lower", "no clear change"):
                rec["prev"] = _r(x["previous_rate"])
                rec["rr"] = _r(x["rate_ratio"], 3)
        else:
            # no estimate for this group in a previous window (data covering fewer than two windows)
            rec["change"] = "not compared (no earlier window)" if ok else "not compared (an estimate is not reliable)"
        states.setdefault(r.state, {}).setdefault(r.indicator, []).append(rec)
    win = p["window"].iloc[0]
    prev = c["previous_window"].iloc[0] if len(c) else ""
    present = set(p["indicator"])
    counts = [k for k in dict.fromkeys(count_indicators) if k in present]
    out.write_text(json.dumps({"window": win, "previous_window": prev, "states": states,
                               **({"count_indicators": counts} if counts else {}),
                               "source": "CDC WONDER Natality, 2016-2024 expanded (NCHS), mother's single race (15 groups), "
                                         "all Hispanic origins" + ("; mother's Hispanic origin (all races) and source of payment for the "
                                                                   "delivery" if len(folders) > 1 else "")
                                         + ". Pooled over the years shown; years with suppressed counts are skipped."},
                              separators=(",", ":")))
    print(f"wrote {out}: {len(states)} states, {out.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
