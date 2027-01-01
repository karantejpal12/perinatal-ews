"""Tests for the read-only assistant tools and the MCP server, on the published results."""
import asyncio
import copy
import json
from pathlib import Path

import pytest

from perinatal_ews import agent_tools as T

ROOT = Path(__file__).resolve().parents[1]
LATEST = ROOT / "results" / "latest" / "latest.json"
EXPLORER = ROOT / "results" / "2024" / "explorer.json"


@pytest.fixture(scope="module")
def res():
    return T.load_results(LATEST)


def test_flag_list_matches_published_counts(res):
    out = T.list_state_flags(res)
    assert out["count"] == res["counts"]["alerts"] + res["counts"]["watch"]
    assert [r["level"] for r in out["flags"]] == sorted((r["level"] for r in out["flags"]), key=lambda l: l != "alert")
    assert out["period"] == res["ytd_label"] and out["data_retrieved"] == res["updated"]
    late = T.list_state_flags(res, "Late or no prenatal care", "alert")
    assert late["count"] > 0 and all(r["indicator"] == "Late or no prenatal care" and r["level"] == "alert"
                                     for r in late["flags"])


def test_state_lookup_by_code_or_name_and_values_are_published(res):
    a, b = T.get_state(res, "wi"), T.get_state(res, "Wisconsin")
    assert a == b and a["state"] == "WI"
    e = res["states_data"]["WI"]["ind"]["preterm_birth"]
    got = a["indicators"]["Preterm birth"]
    assert got["rate_pct"] == round(100 * e["rate"], 2) and got["births"] == e["births"]
    assert got["outlook_full_year"]["chance_flagged"] == e["outlook"]["p_flag"]


def test_explanation_only_uses_reliable_race_results_and_adds_follow_up(res):
    flag = T.list_state_flags(res)["flags"][0]
    ex = T.explain_state_flag(res, flag["state"], flag["indicator"])
    assert ex["level"] in ("alert", "watch") and ex["level_means"]
    ind = T._indicator(flag["indicator"])
    reliable = {r["report"] for r in res["states_data"][flag["state"]]["race"].get(ind, [])
                if r["status"] == "reliable" and r["change"] != "not compared"}
    assert {r["group"] for r in ex["by_mothers_race"]} == reliable
    assert len(ex["suggested_follow_up"]) >= 4 and ex["does_not_mean"]
    assert "AUROC" in ex["outlook_full_year"]["track_record"]
    cov = res["outlook_backtest"]["interval80_coverage"]
    assert f"{int(100 * cov + 0.5)}% of the time" in ex["outlook_full_year"]["track_record"]   # same as the explorer


def test_unknown_state_or_indicator_is_an_error_not_a_guess(res):
    with pytest.raises(T.ToolError):
        T.get_state(res, "Atlantis")
    with pytest.raises(T.ToolError):
        T.list_state_flags(res, "infant mortality")
    with pytest.raises(T.ToolError):
        T.list_state_flags(res, level="everything")


def test_status_reports_period_and_sources(res):
    s = T.data_status(res)
    assert s["latest_month_available"] == res["latest_month_available"] and s["sources"] == res["sources"]
    assert len(s["indicators"]) == 4


def test_mcp_server_lists_and_runs_tools():
    pytest.importorskip("mcp")
    from perinatal_ews.mcp_server import build_server

    server = build_server(str(LATEST))
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert names == {"data_status", "list_state_flags", "get_state", "explain_state_flag", "outlook_track_record",
                     "search_counties", "get_county", "list_counties"}
    out = asyncio.run(server.call_tool("get_state", {"state": "Atlantis"}))
    assert "error" in json.dumps(out, default=str)


def test_mcp_server_runs_county_tools():
    pytest.importorskip("mcp")
    from perinatal_ews.mcp_server import build_server

    server = build_server(str(LATEST), str(EXPLORER))
    out = json.dumps(asyncio.run(server.call_tool("search_counties", {"query": "Hampden, MA"})), default=str)
    assert "25013" in out
    out = json.dumps(asyncio.run(server.call_tool("list_counties", {"filter": "alert", "state": "GA"})), default=str)
    assert "total_matching" in out
    out = json.dumps(asyncio.run(server.call_tool("list_counties", {"filter": "everything"})), default=str)
    assert "Unknown filter" in out
    out = json.dumps(asyncio.run(server.call_tool("get_county", {"fips": "25013"})), default=str)
    assert "Hampden County" in out and "plain_language_brief" in out
    out = json.dumps(asyncio.run(server.call_tool("get_county", {"fips": "zzz"})), default=str)
    assert "County not found" in out


def test_gestational_hypertension_carries_reporting_caveat(res):
    caveat = T._caveats()["gestational_hypertension"]
    assert "20–50%" in caveat
    # Same text as the explorer and its assistant (js/ews-tools.js).
    js = (Path(__file__).resolve().parents[1] / "js" / "ews-tools.js").read_text()
    assert f"gestational_hypertension: '{caveat}'" in js
    st = next(iter(res["states_data"]))
    out = T.get_state(res, st)["indicators"]
    assert out["Gestational hypertension"]["reporting_caveat"] == caveat
    assert all("reporting_caveat" not in v for k, v in out.items() if k != "Gestational hypertension")
    assert T.explain_state_flag(res, st, "gestational_hypertension")["reporting_caveat"] == caveat
    assert T.explain_state_flag(res, st, "preterm_birth")["reporting_caveat"] is None
    gh = T.list_state_flags(res, "gestational_hypertension")
    if gh["count"]:
        assert gh["reporting_caveats"] == {"Gestational hypertension": caveat}
    pre = T.list_state_flags(res, "preterm_birth")
    assert "reporting_caveats" not in pre


def _with_count_indicator(res):
    """The published results plus a synthetic count indicator (teen births per population) in one state."""
    r = copy.deepcopy(res)
    st = next(iter(r["states_data"]))
    r["count_indicators"] = ["teen_birth_rate"]
    r["states_data"][st]["ind"]["teen_birth_rate"] = {
        "level": "alert", "rate": 0.01523, "expected": 0.0121, "rr": 1.259, "births": 412000,
        "full_year_level": "stable", "full_year_rate": 0.0118,
        "outlook": {"proj": 0.0149, "lo": 0.0141, "hi": 0.0157, "p_flag": 0.81, "p_alert": 0.55}}
    r["states_data"][st]["race"]["teen_birth_rate"] = [
        {"g": "Black", "rate": 0.0241, "lo": 0.0222, "hi": 0.0261, "ref": 0.0188, "rr": 1.282, "change": "higher",
         "status": "reliable", "report": "Black"}]
    return r, st


def test_count_indicators_per_1000_population(res):
    r, st = _with_count_indicator(res)
    unit = T.COUNT_RATE_UNIT
    # Listed with the four, found by key or label.
    assert T.data_status(r)["indicators"]["teen_birth_rate"] == "Teen birth rate"
    flags = T.list_state_flags(r, "Teen birth rate")
    assert flags["count"] == 1
    row = flags["flags"][0]
    assert row["rate_per_1000"] == 15.23 and row["expected_per_1000"] == 12.1 and row["population"] == 412000
    assert row["rate_unit"] == unit and not {"rate_pct", "expected_pct", "births"} & row.keys()
    got = T.get_state(r, st)["indicators"]
    tb = got["Teen birth rate"]
    assert tb["rate_per_1000"] == 15.23 and tb["population"] == 412000 and tb["rate_unit"] == unit
    assert tb[f"full_year_{r['full_year_provisional']}"]["rate_per_1000"] == 11.8
    assert tb["outlook_full_year"]["projected_rate_per_1000"] == 14.9
    assert tb["outlook_full_year"]["range80_per_1000"] == [14.1, 15.7]
    assert "rate_pct" not in tb["outlook_full_year"] and "projected_rate_pct" not in tb["outlook_full_year"]
    ex = T.explain_state_flag(r, st, "teen_birth_rate")
    assert ex["rate_per_1000"] == 15.23 and ex["population"] == 412000 and ex["rate_unit"] == unit
    assert ex["by_mothers_race"] == [{"group": "Black", "rate_per_1000": 24.1, "earlier_years_per_1000": 18.8,
                                      "ratio": 1.282, "change": "higher"}]
    # Shares of births in the same file are unchanged.
    assert got["Preterm birth"] == T.get_state(res, st)["indicators"]["Preterm birth"]
    assert T.explain_state_flag(r, st, "preterm_birth") == T.explain_state_flag(res, st, "preterm_birth")
    assert "rate_unit" not in got["Preterm birth"]


def test_outlook_shows_the_backtest_band_for_its_chance(res):
    """With a calibration table, each outlook carries how often a similar chance was flagged in the
    backtest (the explorer's outlookBand); without one (files written before it was added), nothing."""
    r = {**res, "outlook_backtest": {**res["outlook_backtest"], "calibration": [
        {"from": 0.0, "to": 0.05, "n": 800, "flags": 4, "mean_chance": 0.005, "observed": 0.005},
        {"from": 0.5, "to": 0.8, "n": 30, "flags": 21, "mean_chance": 0.65, "observed": 0.7}]}}
    o = T._outlook(r, "preterm_birth", {"proj": 0.1, "lo": 0.09, "hi": 0.11, "p_flag": 0.0, "p_alert": 0.0})
    assert o["backtest_at_similar_chance"] == {"chance_band": [0.0, 0.05], "state_indicator_years": 800,
                                               "flagged_in_full_year": 4, "share_flagged": 0.005}
    assert T._outlook(r, "preterm_birth", {"p_flag": 0.8})["backtest_at_similar_chance"]["chance_band"] == [0.5, 0.8]
    assert "backtest_at_similar_chance" not in T._outlook(r, "preterm_birth", {"p_flag": 0.3})    # empty band
    assert "backtest_at_similar_chance" not in T._outlook(r, "preterm_birth", {"p_flag": 0.5})    # 0.5 is in 20-50%
    no_cal = {**res, "outlook_backtest": {k: v for k, v in res["outlook_backtest"].items() if k != "calibration"}}
    assert "backtest_at_similar_chance" not in T._outlook(no_cal, "preterm_birth", {"p_flag": 0.0})


# ---- 2024 county tools: the same output as the explorer's Ask AI tools (js/ews-tools.js) ----

COUNTY_CASES = {
    "search_counties": [{"query": "Hampden, MA"}, {"query": "Fulton"}, {"query": "jefferson parish"},
                        {"query": "orange, ca"}, {"query": "zzz"}],
    "list_counties": [{"filter": f} for f in T.LIST_FILTERS] + [
        {"filter": "alert", "state": "GA"}, {"filter": "flagged", "state": "pa", "indicator": "preterm_birth"},
        {"filter": "flagged", "indicator": "gestational_hypertension", "limit": 100},
        {"filter": "persistent_burden", "indicator": "low_birth_weight", "limit": 7},
        {"filter": "flagged", "state": "WY"}, {"filter": "subgroup_flag", "limit": 500}],
    # Every county, by FIPS code, plus name lookups and misses.
    "get_county": [{"fips": c["id"]} for c in json.loads(EXPLORER.read_text())["counties"]] + [
        {"fips": q} for q in ("Hampden, MA", "hampden county, ma", "Jefferson, LA", "orleans parish, la",
                              "Anchorage, AK", "Fulton", "zzz", "00000", "")],
}


@pytest.fixture(scope="module")
def county():
    return T.load_county_results(EXPLORER)


def _js_outputs(source: Path, cases: dict | None = None) -> dict:
    """Run the explorer's tools in Node on the same cases (by default COUNTY_CASES)."""
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    script = (f"const EWS = require({json.dumps(str(ROOT / 'js' / 'ews-tools.js'))});"
              f"const D = JSON.parse(require('fs').readFileSync({json.dumps(str(source))}, 'utf8'));"
              f"const cases = {json.dumps(COUNTY_CASES if cases is None else cases)}; const out = {{}};"
              "for (const [n, list] of Object.entries(cases)) out[n] = list.map(a => EWS.TOOLS.find(t => t.name === n).run(D, a));"
              "process.stdout.write(JSON.stringify(out));")
    return json.loads(subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout)


def _get_county(D: dict, fips: str) -> dict:
    try:
        return T.get_county(D, fips)
    except T.ToolError as e:                 # the MCP server returns {"error": ...}, as the explorer's tool does
        return {"error": str(e)}


def _py_outputs(D: dict) -> dict:
    return {"search_counties": [T.search_counties(D, **a) for a in COUNTY_CASES["search_counties"]],
            "list_counties": [T.list_counties(D, **a) for a in COUNTY_CASES["list_counties"]],
            "get_county": [_get_county(D, **a) for a in COUNTY_CASES["get_county"]]}


def test_county_tools_match_the_explorer(county):
    js, py = _js_outputs(EXPLORER), _py_outputs(county)
    assert py == js
    assert py["search_counties"][0] == [{"fips": "25013", "county": "Hampden County", "state": "MA"}]
    assert all(r["state"] == "GA" and r["status"] == "alert" for r in py["list_counties"][len(T.LIST_FILTERS)]["rows"])
    assert any(o["total_matching"] for o in py["list_counties"])


def test_county_list_with_a_count_indicator_matches_the_explorer(county, tmp_path):
    """A synthetic count indicator (per 1,000 population) in one county: rates scaled as in the explorer."""
    D = copy.deepcopy(county)
    D["count_indicators"] = ["teen_birth_rate"]
    D["indicators"]["teen_birth_rate"] = "Teen birth rate"
    c = D["counties"][0]
    c["ind"]["teen_birth_rate"] = {"level": "alert", "rate": 0.0152345, "expected": 0.0121, "rr": 1.259,
                                   "similar": {"expected": 0.0131, "verdict": "higher than similar counties"}}
    f = tmp_path / "explorer.json"
    f.write_text(json.dumps(D))
    py = _py_outputs(D)
    assert {n: py[n] for n in ("search_counties", "list_counties")} == _js_outputs(f, {
        n: COUNTY_CASES[n] for n in ("search_counties", "list_counties")})
    row = next(r for r in T.list_counties(D, "alert", indicator="teen_birth_rate")["rows"])
    assert row["rate"] == 15.235 and row["expected_rate"] == 12.1 and row["similar_counties_rate"] == 13.1
    assert row["rate_unit"] == T.COUNT_RATE_UNIT


def test_county_list_sorts_insufficient_data_last(county, tmp_path):
    """An unusual county with one indicator lacking data: listed after the scored rows, in both tools (the
    explorer's sort compared it by ratio alone before)."""
    D = copy.deepcopy(county)
    c = next(c for c in D["counties"] if c["state"] == "CA")
    c["unusual"] = True
    c["ind"]["preterm_birth"] = {**c["ind"]["preterm_birth"], "level": "insufficient data", "rr": 2.5}
    f = tmp_path / "explorer.json"
    f.write_text(json.dumps(D))
    script = (f"const EWS = require({json.dumps(str(ROOT / 'js' / 'ews-tools.js'))});"
              f"const D = JSON.parse(require('fs').readFileSync({json.dumps(str(f))}, 'utf8'));"
              "process.stdout.write(JSON.stringify(EWS.TOOLS.find(t => t.name === 'list_counties')"
              ".run(D, {filter: 'unusual_data', state: 'CA', limit: 100})));")
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    js = json.loads(subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout)
    py = T.list_counties(D, "unusual_data", state="CA", limit=100)
    assert py == js
    assert py["rows"][-1]["status"] == "insufficient data" and py["rows"][-1]["fips"] == c["id"]
    assert len(py["rows"]) > 1


def test_county_list_errors_and_caveats(county):
    for bad in ({"filter": "everything"}, {"filter": "alert", "indicator": "infant_mortality"},
                {"filter": "alert", "state": "XX"}):
        with pytest.raises(T.ToolError):
            T.list_counties(county, **bad)
    gh = T.list_counties(county, "flagged", indicator="gestational_hypertension")
    if gh["showing"]:
        assert gh["reporting_caveats"] == {"Gestational hypertension": T._caveats()["gestational_hypertension"]}
    assert "reporting_caveats" not in T.list_counties(county, "flagged", indicator="preterm_birth")
    assert "100,000+" in T.list_counties(county, "flagged", state="WY")["note"]


def test_get_county_matches_the_explorer_on_every_county(county):
    py = _py_outputs(county)["get_county"]
    n = len(county["counties"])
    assert all("plain_language_brief" in o for o in py[:n])
    hampden = py[n]
    assert hampden["fips"] == "25013" and py[n + 1] == hampden
    assert hampden["plain_language_brief"].endswith("not confirmed problems.")
    assert py[-3:] == [{"error": T.COUNTY_NOT_FOUND}] * 3
    gh = hampden["indicators"]["Gestational hypertension"]
    assert gh["reporting_caveat"] == T._caveats()["gestational_hypertension"]
    assert list(gh["rates_by_year"]) == [str(y) for y in county["years"]]
    assert any(o.get("need_and_access") for o in py[:n]) and any(o.get("unusual_data_this_year") for o in py[:n])


def test_get_county_with_a_count_indicator_and_edge_cases_matches_the_explorer(county, tmp_path):
    """A synthetic county exercising what the published file lacks: a count indicator (per 1,000), a flagged
    payer subgroup, two persistent indicators, a high next-year risk, a rate that rounds on an exact tie
    (5.25% -> "5.3%", as JavaScript's toFixed does), fields missing from an indicator and an empty context."""
    D = copy.deepcopy(county)
    D["count_indicators"] = ["teen_birth_rate"]
    D["indicators"]["teen_birth_rate"] = "Teen birth rate"
    c = D["counties"][0]
    c["ctx"] = {}
    c["need"] = {"priority": "high", "reasons": "no obstetric unit"}
    c["ind"]["teen_birth_rate"] = {"level": "alert", "rate": 0.0152345, "expected": 0.0121, "rr": 1.259,
                                   "births": 41000, "trend": [0.011, None, 0.0152345],
                                   "subgroups": {"Medicaid": {"level": "watch", "rate": 0.02, "expected": 0.017}},
                                   "similar": {"rate": 0.0152, "expected": 0.0131, "low": 0.01, "high": 0.014,
                                               "verdict": "higher than similar counties"},
                                   "persistent": {"status": "persistent", "years_worst": 4, "years_ranked": 5}}
    pt = c["ind"]["preterm_birth"]
    pt.update({"level": "watch", "rate": 0.0525, "risk": 0.45,
               "persistent": {**pt["persistent"], "status": "persistent", "years_worst": 3}})
    del pt["excess"]
    f = tmp_path / "explorer.json"
    f.write_text(json.dumps(D))
    js = _js_outputs(f, {"get_county": [{"fips": c["id"]}]})["get_county"][0]
    py = T.get_county(D, c["id"])
    assert py == js
    tb = py["indicators"]["Teen birth rate"]
    assert tb["rate"] == 15.235 and tb["population"] == 41000 and tb["rate_unit"] == T.COUNT_RATE_UNIT
    assert tb["rates_by_year"] == {"2016": 11.0, "2017": None, "2018": 15.235}
    assert tb["subgroups"]["Medicaid"]["rate"] == 20.0
    assert "excess_cases" not in py["indicators"]["Preterm birth"] and py["county_context"] == {}
    b = py["plain_language_brief"]
    assert "preterm birth (watch: 5.3% against" in b and "15.2 per 1,000" in b
    assert "teen birth rate among medicaid births (watch, 20.0 per 1,000)" in b
    assert "45% chance" in b and "in most years of" in b and "Need and access (high priority)" in b
    assert T._to_fixed(0.125, 2) == "0.13" and T._to_fixed(2.5, 0) == "3"


def test_find_county_needs_a_single_match(county):
    assert T.find_county(county, "25013")["name"] == "Hampden County"
    assert T.find_county(county, "Washington") is None            # several counties match
    assert T.find_county(county, None) is None
