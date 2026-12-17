"""Docstrings of the public API: present, accurate and with working examples.

Modules are added to DOCUMENTED as their docstrings are completed (see docs/ROADMAP.md).
"""
from __future__ import annotations

import doctest
import importlib
import inspect
import re

import pandas as pd
import pytest

import numpy as np

from perinatal_ews import context, latest, outlook, pooling, synthetic
from perinatal_ews.config import load_config
from perinatal_ews.detect import detect

DOCUMENTED = ["perinatal_ews.detect", "perinatal_ews.pooling", "perinatal_ews.latest", "perinatal_ews.outlook",
              "perinatal_ews.context"]


def _public(module):
    return {
        name: obj for name, obj in vars(module).items()
        if not name.startswith("_")
        and (inspect.isfunction(obj) or inspect.isclass(obj))
        and obj.__module__ == module.__name__
    }


@pytest.mark.parametrize("name", DOCUMENTED)
def test_every_public_function_has_a_docstring(name):
    module = importlib.import_module(name)
    assert inspect.getdoc(module), f"{name} has no module docstring"
    missing = [n for n, obj in _public(module).items() if not inspect.getdoc(obj)]
    assert not missing, f"{name}: no docstring for {missing}"


@pytest.mark.parametrize("name", DOCUMENTED)
def test_docstring_examples_run(name):
    module = importlib.import_module(name)
    result = doctest.testmod(module, optionflags=doctest.NORMALIZE_WHITESPACE)
    assert result.failed == 0


def _documented_columns(doc: str) -> set[str]:
    returns = doc.split("Returns", 1)[1]
    returns = returns.split("each is defined in", 1)[0].split("Examples", 1)[0]
    return set(re.findall(r"``(\w+)``", returns))


def test_detect_docstring_names_every_output_column():
    tidy, _ = synthetic.generate(seed=0)
    out = detect(tidy, load_config(), target_year=int(tidy["year"].max()))
    assert not out.empty
    assert _documented_columns(inspect.getdoc(detect)) == set(out.columns)


def test_detect_docstring_names_every_detection_setting_it_reads():
    """Every ``det[...]`` / ``det.get(...)`` key the code reads is listed under `config`."""
    source = inspect.getsource(detect)
    read = set(re.findall(r'det(?:\[|\.get\()"(\w+)"', source))
    doc = inspect.getdoc(detect)
    config_part = doc.split("config:", 1)[1].split("target_year:", 1)[0]
    listed = set(re.findall(r"``(\w+)``", config_part))
    assert read, "no settings found in detect's source"
    assert read <= listed, f"settings read but not documented: {sorted(read - listed)}"


def test_detect_returns_empty_frame_when_no_subgroup_matches():
    tidy, _ = synthetic.generate(seed=0)
    assert detect(tidy, load_config(), subgroups=["no such subgroup"]).empty


def _state_race_tidy(years=range(2016, 2025)):
    """Synthetic state counts by race, with one small group suppressed in some years."""
    rows = []
    for state in ("AK", "HI"):
        for year in years:
            for sub, den in (("All", 5000.0), ("Samoan", 60.0), ("Hawaiian", 300.0), ("Chinese", 400.0)):
                num = None if (sub == "Samoan" and year % 3 == 0) else round(den * 0.1)
                rows.append({"geo_id": state, "geo_name": state, "state": state, "year": year,
                             "indicator": "preterm", "subgroup": sub, "numerator": num, "denominator": den})
    return pd.DataFrame(rows)


def test_to_state_docstring_names_every_output_column():
    tidy, _ = synthetic.generate(seed=0)
    tidy = tidy.assign(unknown=1.0, unknown_as_case=1.0)
    assert _documented_columns(inspect.getdoc(pooling.to_state)) == set(pooling.to_state(tidy).columns)


def test_pooled_estimates_docstring_names_every_output_column():
    out = pooling.pooled_estimates(_state_race_tidy(), window=3)
    assert not out.empty
    assert _documented_columns(inspect.getdoc(pooling.pooled_estimates)) == set(out.columns)


def test_pooled_estimates_returns_empty_frame_when_no_window_fits():
    assert pooling.pooled_estimates(_state_race_tidy(years=[2023, 2024]), window=3).empty


def test_compare_windows_docstring_names_every_output_column():
    out = pooling.compare_windows(pooling.pooled_estimates(_state_race_tidy(), window=3), window=3)
    assert not out.empty
    documented = _documented_columns(inspect.getdoc(pooling.compare_windows))
    assert documented == set(out.columns) == set(pooling.COMPARISON_COLUMNS)


def test_choose_reported_docstring_names_the_columns_it_adds():
    pooled = pooling.pooled_estimates(_state_race_tidy(), window=3)
    added = set(pooling.choose_reported(pooled).columns) - set(pooled.columns)
    returns = inspect.getdoc(pooling.choose_reported).split("Returns", 1)[1].split("Examples", 1)[0]
    assert added == {"combined_from", "report_as"}
    assert added <= set(re.findall(r"``(\w+)``", returns))


def test_small_numbers_analysis_matches_its_documented_steps():
    """The docstring says it is add_combined_groups, pooled_estimates, choose_reported, compare_windows."""
    tidy = _state_race_tidy()
    p, c = pooling.small_numbers_analysis(tidy, window=3)
    steps = pooling.choose_reported(pooling.pooled_estimates(pooling.add_combined_groups(tidy), window=3))
    pd.testing.assert_frame_equal(p, steps)
    pd.testing.assert_frame_equal(c, pooling.compare_windows(steps, window=3))


def _section(doc: str, start: str, end: str | None = None) -> set[str]:
    part = doc.split(start, 1)[1]
    if end:
        part = part.split(end, 1)[0]
    return set(re.findall(r"``(\w+)``", part))


@pytest.fixture(scope="module")
def latest_run(tmp_path_factory):
    from test_pipeline import _synthetic_state_feed

    prov, base = _synthetic_state_feed()
    meta = {"ytd_year": 2026, "ytd_through_month": 8, "latest_month_available": "2026-08",
            "latest_month_completeness": 0.99, "excluded_latest_month": False,
            "provisional_years": [2025, 2026], "fetched_at": "2026-10-14", "sources": {}}
    out = tmp_path_factory.mktemp("latest")
    return prov, base, latest.run_latest(prov, base, meta, load_config(), out), out


def test_build_tidy_docstring_names_every_output_column(latest_run):
    prov, base, _, _ = latest_run
    t, _ = latest.build_tidy(prov, base, 8)
    returns = inspect.getdoc(latest.build_tidy).split("Returns", 1)[1].split("Examples", 1)[0]
    assert set(re.findall(r"``(\w+)``", returns)) == set(t.columns)


def test_compare_to_recent_docstring_names_every_output_column(latest_run):
    prov, _, res, _ = latest_run
    assert not res["race"].empty
    out = latest.compare_to_recent(prov, 2026, [2023, 2024, 2025])
    assert _documented_columns(inspect.getdoc(latest.compare_to_recent)) == set(out.columns)


def test_choose_months_docstring_names_every_key_it_returns():
    mb = pd.DataFrame({"year": [2025] * 3 + [2026] * 3, "month": [1, 2, 3] * 2, "births": [300] * 6})
    doc = inspect.getdoc(latest.choose_months)
    assert _section(doc, "Returns", "Raises") >= set(latest.choose_months(mb))


def test_run_latest_docstring_names_its_results_and_metadata(latest_run):
    _, _, res, out = latest_run
    doc = inspect.getdoc(latest.run_latest)
    returns = _section(doc, "Returns")
    assert set(res) <= returns and set(res["meta"]) <= returns
    assert set(res["meta"]["counts"]) <= returns
    written = {p.name for p in out.iterdir()}
    assert written == {"state_detections_ytd.csv", "state_detections_2025_provisional.csv",
                       "state_race_ytd.csv", "latest_meta.json"}
    listed = set(re.findall(r"``(\w+\.(?:csv|json))``", doc.split("Writes", 1)[1].split("Returns", 1)[0]))
    assert {n.replace("2025", "YYYY") for n in written} == listed


def test_run_latest_docstring_names_every_meta_key_it_reads():
    source = inspect.getsource(latest.run_latest)
    read = set(re.findall(r'meta(?:\[|\.get\()"(\w+)"', source))
    listed = _section(inspect.getdoc(latest.run_latest), "meta:", "config:")
    assert read and read <= listed, f"meta keys read but not documented: {sorted(read - listed)}"


def test_explorer_payload_docstring_names_every_key(latest_run):
    _, _, res, _ = latest_run
    before = dict(res["meta"])
    p = latest.explorer_payload(res)
    assert res["meta"] == before                     # the result is not changed
    doc = _section(inspect.getdoc(latest.explorer_payload), "Returns")
    keys = {"states_data"}
    for st in p["states_data"].values():
        keys |= set(st)
        for e in st["ind"].values():
            keys |= set(e)
        for rows in st["race"].values():
            for r in rows:
                keys |= set(r)
    assert keys <= doc, f"undocumented keys: {sorted(keys - doc)}"


@pytest.fixture(scope="module")
def outlook_inputs():
    from test_pipeline import _synthetic_state_feed

    prov, base = _synthetic_state_feed()
    ytd, _ = latest.build_tidy(prov, base, 8, "ytd")
    full, _ = latest.build_tidy(prov, base, 8, "full")
    full = full[full["year"] < 2026]
    return ytd, full, outlook.remaining_table(ytd, full), load_config()


def _returned_columns(func) -> set[str]:
    return _section(inspect.getdoc(func), "Returns")


def test_remaining_table_docstring_names_every_output_column(outlook_inputs):
    _, _, rem, _ = outlook_inputs
    assert not rem.empty and 2026 not in set(rem["year"])          # the incomplete year is left out
    assert _returned_columns(outlook.remaining_table) == set(rem.columns)


def test_seasonal_step_docstring_names_every_output_column(outlook_inputs):
    _, _, rem, _ = outlook_inputs
    step = outlook.seasonal_step(rem, 2026)
    assert _section(inspect.getdoc(outlook.seasonal_step), "Returns", "Raises") == set(step.columns)
    assert step["w"].between(0, 1).all()
    with pytest.raises(ValueError):
        outlook.seasonal_step(rem, 2010)                           # no earlier years, as documented


def test_error_components_and_variances_match_their_docstrings(outlook_inputs):
    _, _, rem, _ = outlook_inputs
    err = outlook.error_components(rem, [2024, 2025])
    assert _returned_columns(outlook.error_components) == set(err.columns)
    v = outlook.variance_from_errors(err)
    assert set(v) == set(rem["indicator"])
    assert all(set(x) == {"var_national", "var_state"} and min(x.values()) >= 0 for x in v.values())


def test_simulate_and_outlook_docstrings_name_every_output_column(outlook_inputs):
    ytd, full, rem, cfg = outlook_inputs
    sim = outlook.simulate(ytd, full, outlook.seasonal_step(rem, 2026),
                           outlook.variance_from_errors(outlook.error_components(rem, [2024, 2025])),
                           cfg, 2026, n_draws=3)
    assert _returned_columns(outlook.simulate) == set(sim.columns)
    ol = outlook.outlook(ytd, full, cfg, 2026, [2024, 2025], n_draws=3)
    assert _returned_columns(outlook.outlook) == set(ol.columns) == set(sim.columns)


def test_backtest_docstring_names_its_columns_and_summary_keys(outlook_inputs):
    ytd, full, _, cfg = outlook_inputs
    rows, summary = outlook.backtest(ytd, full, cfg, [2024, 2025], n_draws=3)
    doc = inspect.getdoc(outlook.backtest)
    rows_doc = _section(doc, "rows :", "summary :")
    summary_doc = _section(doc, "summary :", "Raises")
    added = rows_doc - {"lower_is_worse"}                         # "the columns of `simulate`, plus ..."
    assert _returned_columns(outlook.simulate) | added == set(rows.columns)
    keys = set(summary) | set(summary["outlook"]) | set(summary["outlook_at_50pct"])
    keys |= set(summary.get("year_so_far_z_score", {}))
    assert "year_so_far_z_score" in summary and keys <= summary_doc, sorted(keys - summary_doc)
    with pytest.raises(ValueError):
        outlook.backtest(ytd, full, cfg, [2018], n_draws=2, forward_only=True)


def test_outlook_with_backtest_matches_its_docstring(outlook_inputs):
    ytd, full, _, cfg = outlook_inputs
    _, summary = outlook.outlook_with_backtest(ytd, full, cfg, 2026, [2024, 2025], 8, n_draws=2,
                                               backtest_draws=2)
    assert summary["months_known"] == 8
    assert "months_known" in _section(inspect.getdoc(outlook.outlook_with_backtest), "summary :")
    complete = full[full["year"] <= 2025]                          # January to December: nothing to project
    _, none = outlook.outlook_with_backtest(complete, full[full["year"] < 2025], cfg, 2025, [2024], 12)
    assert none is None


def test_score_archived_docstring_names_every_key(outlook_inputs):
    ytd, full, _, cfg = outlook_inputs
    ol = outlook.outlook(ytd, full[full["year"] < 2025], cfg, 2025, [2023, 2024], n_draws=3)
    scores = outlook.score_archived(ol, detect(full, cfg, target_year=2025))
    assert scores["state_indicators"] == len(ol)
    assert set(scores) <= _returned_columns(outlook.score_archived)


@pytest.fixture(scope="module")
def context_inputs():
    from test_data_dictionary import _fictional_context

    tidy, _ = synthetic.generate(seed=3)
    tidy = tidy[tidy["subgroup"] == "All"]
    rng = np.random.default_rng(3)
    ctx = _fictional_context(tidy["geo_id"].unique(), seed=3)
    for col in context.BENCHMARK_COLUMNS:
        if col not in ctx:
            ctx[col] = rng.normal(20, 5, len(ctx))
    ctx["hospitals_ld_status_unknown"] = 0
    return tidy, ctx, detect(tidy, load_config())


def test_add_context_features_docstring_names_every_column_it_adds(context_inputs):
    tidy, ctx, _ = context_inputs
    feats = tidy[["geo_id", "year", "denominator"]].rename(columns={"denominator": "births"})
    added = set(context.add_context_features(feats, ctx).columns) - set(feats.columns)
    assert added == set(context.CONTEXT_FEATURES)
    assert added <= _returned_columns(context.add_context_features)


def test_add_context_features_never_uses_a_later_overdose_year():
    ctx = pd.DataFrame({"overdose_rate_2021": [10.0], "overdose_rate_2022": [99.0]},
                       index=pd.Index(["01001"], name="geo_id"))
    feats = pd.DataFrame({"geo_id": ["01001"] * 3, "year": [2020, 2021, 2022], "births": [100] * 3})
    out = context.add_context_features(feats, ctx)
    assert out["ctx_overdose_rate"].tolist()[1:] == [10.0, 99.0]
    assert pd.isna(out["ctx_overdose_rate"].iloc[0])           # 2020 is missing; 2021 is not used


def test_need_access_docstring_names_every_output_column(context_inputs):
    _, ctx, det = context_inputs
    scores = det[["geo_id", "indicator"]].drop_duplicates().assign(risk=0.5)
    na = context.need_access(det, ctx, scores)
    assert len(na) and na["forecast_signals"].notna().all()
    assert _returned_columns(context.need_access) == set(na.columns)
    assert list(na["priority"]) == sorted(na["priority"])      # "high" before "review", as documented


def test_need_access_leaves_out_context_columns_it_lacks(context_inputs):
    _, ctx, det = context_inputs
    na = context.need_access(det, ctx.drop(columns=["ld_hospitals"]))
    assert "ld_hospitals" not in na.columns and not na["thin_delivery_capacity"].any()


def test_benchmark_docstring_names_every_output_column(context_inputs):
    tidy, ctx, _ = context_inputs
    scores, quality = context.benchmark(tidy, ctx, load_config())
    doc = inspect.getdoc(context.benchmark)
    assert len(scores) and len(quality)
    assert _section(doc, "scores :", "quality :") == set(scores.columns)
    assert _section(doc, "quality :", "Each output column") == set(quality.columns)
    same, _ = context.benchmark(tidy, ctx, config={})                  # config is not read
    pd.testing.assert_frame_equal(scores, same)
