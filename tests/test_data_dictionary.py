r"""docs/data_dictionary.md matches the columns of the published results files it documents.

Each `## \`file.csv\`` section's table lists the file's columns in order; a change to a
file's columns, or a column added to or dropped from the page, fails here.
"""

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from perinatal_ews import config as cfgmod
from perinatal_ews import anomaly, context, detect, equity, forecast, monitor, persistent, synthetic, typology

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "docs" / "data_dictionary.md").read_text()
RESULTS = ROOT / "results" / "2024"
LATEST = ROOT / "results" / "latest"
LATEST_FILES = ("state_detections_ytd.csv", "state_detections_YYYY_provisional.csv", "state_race_ytd.csv",
                "outlook.csv")
# Written only when the input has unknown counts; the published data have none yet.
UNKNOWN_FILES = ("unknown_sensitivity.csv", "drift_completeness.csv")
# Written by `perinatal-ews pooled`, once per published folder.
POOLED_FILES = ("pooled_estimates.csv", "pooled_comparison.csv")
POOLED_DIRS = ("state_race", "state_groups")
AS_CASE_COLUMNS = ("unknown_as_case", "rate_as_case", "z_as_case", "level_as_case", "changed_as_case",
                   "change_as_case")


def documented() -> dict[str, list[str]]:
    """File name -> columns listed in its section's table, in order."""
    out = {}
    for m in re.finditer(r"^## `([^`]+)`\n(.*?)(?=^## |\Z)", PAGE, re.M | re.S):
        cols = re.findall(r"^\| `([^`]+)` \|", m.group(2), re.M)
        out[m.group(1)] = cols
    return out


DOCS = documented()
FORECAST_TABLES = ("metrics", "folds", "by_size", "by_indicator", "by_characteristic", "calibration", "importance",
                   "feature_drift")
# Written by `run` since the code was added, so not yet in the published folder until the next update.
NEW_FILES = ("forecast_by_characteristic.csv",)
CONTEXT_FILES = ("context_benchmark.csv", "context_benchmark_quality.csv", "county_typology.csv",
                 "typology_summary.csv", "typology_profiles.csv", "typology_quality.json", "need_access.csv")


def test_page_documents_the_detection_files():
    assert {"detections.csv", "persistent_burden.csv", "data_quality.csv", "data_anomalies.csv",
            "distribution_drift.csv", "backtest.csv"} <= set(DOCS)
    assert {f"forecast_{n}.csv" for n in ("scores", *FORECAST_TABLES)} <= set(DOCS)
    assert {"state_patterns.csv", "subgroup_gaps.csv", *CONTEXT_FILES} <= set(DOCS)
    assert set(LATEST_FILES) <= set(DOCS)
    assert set(UNKNOWN_FILES) <= set(DOCS)
    assert set(POOLED_FILES) <= set(DOCS)
    for name, cols in DOCS.items():
        assert cols, f"{name}: no columns listed"
        assert len(cols) == len(set(cols)), f"{name}: a column is listed twice"


def _published_path(name: str) -> Path:
    if name in POOLED_FILES:
        return RESULTS / POOLED_DIRS[0] / name  # the other folder is checked in test_pooled_folders_match
    if name not in LATEST_FILES:
        return RESULTS / name
    if "YYYY" in name:
        found = sorted(LATEST.glob(name.replace("YYYY", "[0-9][0-9][0-9][0-9]")))
        assert len(found) == 1, f"{name}: expected one such file in results/latest, found {found}"
        return found[0]
    return LATEST / name


@pytest.mark.parametrize("name", sorted(DOCS))
def test_columns_match_published_file(name):
    path = _published_path(name)
    if name in UNKNOWN_FILES and not path.exists():
        pytest.skip(f"{name} is written only when the input has unknown counts")
    if name in NEW_FILES and not path.exists():
        pytest.skip(f"{name} is published with the next update")
    assert path.exists(), f"{name} is documented but not in {path.parent.relative_to(ROOT)}"
    if name.endswith(".json"):
        header = list(json.loads(path.read_text()))
        assert header == DOCS[name], f"{name}: keys {header} differ from the data dictionary"
        return
    header = list(pd.read_csv(path, nrows=0).columns)
    if name == "unknown_sensitivity.csv" and "unknown_as_case" not in header:
        header += list(AS_CASE_COLUMNS)  # optional columns, written only with the eclampsia export
    assert header == DOCS[name], f"{name}: file columns {header} differ from the data dictionary"


def test_columns_match_what_the_code_writes():
    """The code that writes each file still produces the documented columns (on synthetic data)."""
    cfg = cfgmod.load_config()
    tidy, _ = synthetic.generate(seed=1)
    year = int(tidy["year"].max())
    produced = {
        "detections.csv": detect.detect(tidy, cfg, target_year=year),
        "persistent_burden.csv": persistent.persistent_burden(tidy, cfg, end_year=year),
        "data_quality.csv": monitor.data_quality(tidy, year),
        "distribution_drift.csv": monitor.distribution_drift(tidy, cfg, year),
        "backtest.csv": monitor.backtest(tidy, cfg),
        "data_anomalies.csv": anomaly.record_anomalies(tidy),
        "subgroup_gaps.csv": equity.subgroup_gaps(tidy, cfg, year),
    }
    res = produced["detections.csv"]
    produced["state_patterns.csv"] = monitor.state_clusters(res, tidy, cfg, min_share=0.0)
    assert len(produced["state_patterns.csv"]) and len(produced["subgroup_gaps.csv"])
    for name, frame in produced.items():
        assert list(frame.columns) == DOCS[name], name


def _fictional_context(geo_ids, seed=0) -> pd.DataFrame:
    """Made-up county context with every source column the forecast reads."""
    rng = np.random.default_rng(seed)
    ctx = pd.DataFrame(index=pd.Index(sorted(geo_ids), name="geo_id"))
    for col, _ in context.STATIC_FEATURES.values():
        ctx[col] = rng.normal(20, 5, len(ctx))
    for y in context.OVERDOSE_YEARS:
        ctx[f"overdose_rate_{y}"] = rng.gamma(4, 8, len(ctx))
    ctx["moud_facilities"] = rng.poisson(5, len(ctx))
    ctx["preg_moud_medicaid_facilities"] = rng.poisson(1, len(ctx))
    ctx["ld_hospitals"] = rng.integers(0, 4, len(ctx))
    return ctx


def test_forecast_columns_match_what_the_code_writes():
    """run_forecast with county context, as for the published files, writes the documented columns."""
    cfg = cfgmod.load_config()
    tidy, _ = synthetic.generate(seed=7, onset_years=3, n_injected=30)
    tidy = tidy[tidy["subgroup"] == "All"]
    fc = forecast.run_forecast(tidy, cfg, context=_fictional_context(tidy["geo_id"].unique()))
    assert fc.context_used
    produced = {"forecast_scores.csv": fc.scores, **{f"forecast_{n}.csv": getattr(fc, n) for n in FORECAST_TABLES}}
    for name, frame in produced.items():
        expected = DOCS[name]
        if name == "forecast_importance.csv" and fc.selected_model == forecast.GBC_NAME:
            # The context model's own importance is then in `importance`; see the page.
            expected = [c for c in expected if c != "importance_context_model"]
        assert list(frame.columns) == expected, name


def test_empty_state_and_subgroup_files_keep_their_columns():
    """With nothing to report, the files are written with their header (a headerless CSV cannot be read back)."""
    cfg = cfgmod.load_config()
    tidy, _ = synthetic.generate(seed=1)
    res = detect.detect(tidy, cfg)
    empty = {
        "no state reaches the share flagged": monitor.state_clusters(res, tidy, cfg, min_share=1.01),
        "no detection scored": monitor.state_clusters(res.iloc[0:0], tidy, cfg),
    }
    for why, frame in empty.items():
        assert frame.empty and list(frame.columns) == DOCS["state_patterns.csv"], why
    totals = tidy[tidy["subgroup"] == "All"]
    one_group = tidy[tidy["subgroup"].isin(["All", "Medicaid"])]
    for frame in (equity.subgroup_gaps(totals, cfg), equity.subgroup_gaps(one_group, cfg)):
        assert frame.empty and list(frame.columns) == DOCS["subgroup_gaps.csv"]


def test_context_columns_match_what_the_code_writes():
    """need_access, benchmark and county_typology with county context write the documented columns."""
    cfg = cfgmod.load_config()
    tidy, _ = synthetic.generate(seed=3)
    tidy = tidy[tidy["subgroup"] == "All"]
    ids = sorted(tidy["geo_id"].unique())
    rng = np.random.default_rng(3)
    ctx = _fictional_context(ids, seed=3)
    for col in context.BENCHMARK_COLUMNS:
        if col not in ctx:
            ctx[col] = rng.normal(20, 5, len(ctx))
    ctx["overdose_rate_2024"] = rng.gamma(4, 8, len(ctx))
    res = detect.detect(tidy, cfg)
    produced = {"need_access.csv": context.need_access(res, ctx)}
    produced["context_benchmark.csv"], produced["context_benchmark_quality.csv"] = context.benchmark(tidy, ctx, cfg)
    typ = typology.county_typology(tidy, ctx)
    produced.update(zip(("county_typology.csv", "typology_summary.csv", "typology_profiles.csv"), typ[:3]))
    for name, frame in produced.items():
        assert len(frame), f"{name}: nothing produced on the synthetic data"
        assert list(frame.columns) == DOCS[name], name
    assert list(typ[3]) == DOCS["typology_quality.json"]


def test_year_so_far_columns_match_what_the_monthly_update_writes(tmp_path):
    """run_latest and the outlook, on fictional monthly state counts, write the documented columns."""
    from perinatal_ews import latest, outlook
    from test_pipeline import _synthetic_state_feed

    cfg = cfgmod.load_config()
    prov, base = _synthetic_state_feed()
    meta = {"ytd_year": 2026, "ytd_through_month": 8, "latest_month_available": "2026-08",
            "provisional_years": [2025, 2026], "fetched_at": "2026-10-14"}
    res = latest.run_latest(prov, base, meta, cfg, tmp_path)
    written = sorted(f.name for f in tmp_path.glob("*.csv"))
    assert written == ["state_detections_2025_provisional.csv", "state_detections_ytd.csv", "state_race_ytd.csv"]
    for f in written:
        doc = "state_detections_YYYY_provisional.csv" if "provisional" in f else f
        assert list(pd.read_csv(tmp_path / f, nrows=0).columns) == DOCS[doc], f
    assert len(res["race"]) and set(res["race"]["change"]) <= {"higher", "lower", "no clear change", "not compared"}

    ytd = res["ytd_tidy"]
    full, _ = latest.build_tidy(prov, base, 8, "full")
    projected = outlook.outlook(ytd, full[full["year"] < 2026], cfg, 2026, [2024, 2025], n_draws=5)
    complete = outlook.outlook(full[full["year"] <= 2025], full[full["year"] < 2025], cfg, 2025, [2024])
    for frame in (projected, complete):
        assert len(frame) and list(frame.columns) == DOCS["outlook.csv"]
    assert set(complete["p_flag"]) <= {0.0, 1.0}


def test_missing_data_columns_match_what_the_code_writes(tmp_path):
    """run on synthetic data with unknown counts writes the documented columns, with and without the
    eclampsia export; the `_as_case` columns are the last ones and appear only with it."""
    from perinatal_ews.cli import main
    from perinatal_ews.missing import drift_completeness, unknown_sensitivity

    cfg = cfgmod.load_config()
    tidy, _ = synthetic.generate(seed=7)
    tidy = tidy[tidy["subgroup"] == "All"].copy()
    tidy["unknown"] = (tidy["denominator"] * 0.01).round()
    year = int(tidy["year"].max())
    # A few areas lose completeness in the target year, so drift_completeness lists them.
    worse = sorted(tidy["geo_id"].unique())[:3]
    tidy.loc[tidy["geo_id"].isin(worse) & (tidy["year"] == year), "unknown"] *= 10
    f = tmp_path / "tidy.csv"
    tidy.to_csv(f, index=False)
    main(["run", "--input", str(f), "--out", str(tmp_path / "out")])
    for name in UNKNOWN_FILES:
        written = pd.read_csv(tmp_path / "out" / name, dtype={"geo_id": str})
        assert len(written), name
        expected = [c for c in DOCS[name] if c not in AS_CASE_COLUMNS]
        assert list(written.columns) == expected, name
    dc = pd.read_csv(tmp_path / "out" / "drift_completeness.csv", dtype={"changed_geo_ids": str})
    assert (dc["areas_changed"] == len(worse)).all()
    assert set(dc["changed_geo_ids"]) == {";".join(map(str, worse))}

    rules = tidy.assign(unknown_as_case=np.where(tidy["indicator"] == "gestational_hypertension", 0.0, np.nan))
    sens = unknown_sensitivity(rules, cfg)
    assert list(sens.columns) == DOCS["unknown_sensitivity.csv"]
    assert list(DOCS["unknown_sensitivity.csv"][-len(AS_CASE_COLUMNS):]) == list(AS_CASE_COLUMNS)
    # With nothing to score, the files keep their header.
    no_rows = tidy.iloc[0:0]
    assert list(unknown_sensitivity(no_rows, cfg, target_year=year).columns) == [
        c for c in DOCS["unknown_sensitivity.csv"] if c not in AS_CASE_COLUMNS]
    assert list(drift_completeness(no_rows, cfg, target_year=year).columns) == DOCS["drift_completeness.csv"]


@pytest.mark.parametrize("folder", POOLED_DIRS)
@pytest.mark.parametrize("name", POOLED_FILES)
def test_pooled_folders_match(folder, name):
    """Both published folders of pooled state results have the documented columns."""
    path = RESULTS / folder / name
    assert path.exists(), f"{name} is documented but not in results/2024/{folder}"
    assert list(pd.read_csv(path, nrows=0).columns) == DOCS[name], f"{folder}/{name}"


def test_pooled_columns_match_what_the_code_writes(tmp_path):
    """`perinatal-ews pooled` on synthetic state counts by race writes the documented columns; with too few
    years for a previous window, the comparison is written with its header and the explorer build reads it."""
    import importlib.util

    from perinatal_ews.cli import main
    from test_state_race_schema import _synthetic_state_race

    tidy = _synthetic_state_race()
    tidy.to_csv(tmp_path / "tidy.csv", index=False)
    main(["pooled", "--input", str(tmp_path / "tidy.csv"), "--window", "3", "--out", str(tmp_path / "full")])
    est = pd.read_csv(tmp_path / "full" / "pooled_estimates.csv")
    cmp_ = pd.read_csv(tmp_path / "full" / "pooled_comparison.csv")
    assert list(est.columns) == DOCS["pooled_estimates.csv"]
    assert list(cmp_.columns) == DOCS["pooled_comparison.csv"]
    assert len(cmp_) and (est["combined_from"].notna()).any()

    # Five years (2020-2024) give one full window and no previous one to compare with.
    tidy[tidy["year"] >= 2020].to_csv(tmp_path / "short.csv", index=False)
    main(["pooled", "--input", str(tmp_path / "short.csv"), "--window", "3", "--out", str(tmp_path / "short")])
    short = pd.read_csv(tmp_path / "short" / "pooled_comparison.csv")
    assert short.empty and list(short.columns) == DOCS["pooled_comparison.csv"]
    spec = importlib.util.spec_from_file_location("build_explorer_data", ROOT / "scripts" / "build_explorer_data.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    build._state_race(tmp_path / "short", tmp_path / "state_race.json")
    d = json.loads((tmp_path / "state_race.json").read_text())
    assert d["window"] == "2022-2024" and d["previous_window"] == ""
    rows = [r for s in d["states"].values() for rs in s.values() for r in rs]
    assert {r["change"] for r in rows if r["status"] == "reliable"} == {"not compared (no earlier window)"}
    assert {r["change"] for r in rows if r["status"] != "reliable"} <= {"not compared (an estimate is not reliable)"}
    assert not any("prev" in r or "rr" in r for r in rows)
