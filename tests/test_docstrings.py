"""Docstrings of the public API: present, accurate and with working examples.

Modules are added to DOCUMENTED as their docstrings are completed (see docs/ROADMAP.md).
"""
from __future__ import annotations

import doctest
import importlib
import inspect
import re

import pytest

from perinatal_ews import synthetic
from perinatal_ews.config import load_config
from perinatal_ews.detect import detect

DOCUMENTED = ["perinatal_ews.detect"]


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
    returns = returns.split("each is defined in", 1)[0]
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
