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

from perinatal_ews import pooling, synthetic
from perinatal_ews.config import load_config
from perinatal_ews.detect import detect

DOCUMENTED = ["perinatal_ews.detect", "perinatal_ews.pooling"]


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
