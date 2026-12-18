"""CONTRIBUTING.md works as written: its commands, its example indicator and the files it names.

Links are checked by test_doc_links.py.
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from perinatal_ews.cli import main
from perinatal_ews.config import core_indicators, load_config

ROOT = Path(__file__).resolve().parents[1]
GUIDE = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")


def _blocks(language: str) -> list[str]:
    return re.findall(rf"^```{language}\n(.*?)^```", GUIDE, re.M | re.S)


def _example_commands() -> list[list[str]]:
    lines = [line.split() for block in _blocks("bash") for line in block.splitlines()]
    return [words[1:] for words in lines if words[0] == "perinatal-ews"]


def test_guide_is_linked_from_the_readme():
    assert "(CONTRIBUTING.md)" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_test_commands_are_the_ones_run_on_github():
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    ci = [c for c in re.findall(r"run: (.+)", workflow)]
    guide = [line for block in _blocks("bash") for line in block.splitlines()]
    assert len(ci) == 3
    assert [c for c in ci if c not in guide] == []


def _write_export(path: Path, column: str, case: str) -> None:
    """A CDC WONDER-style export: 30 fictional counties, 2016-2024; the first one jumps in 2024."""
    rng = np.random.default_rng(1)
    head = ["Notes", "County", "County Code", "Year", "Year Code", column, f"{column} Code", "Births"]
    rows = ["\t".join(f'"{h}"' for h in head)]
    for i in range(30):
        for year in range(2016, 2025):
            cases = int(rng.binomial(8000, 0.09 if (i, year) == (0, 2024) else 0.03))
            for label, n in ((case, cases), ("No", 8000 - cases), ("Unknown or Not Stated", 40)):
                cells = ["", f"Example {i} County, MA", f"90{i:03d}", year, year, label, label[0], n]
                rows.append("\t".join(f'"{c}"' if c != "" else "" for c in cells))
    path.write_text("\n".join(rows) + '\n"---"\n"Dataset: synthetic"\n')


def test_example_indicator_runs_with_the_commands_shown(tmp_path, monkeypatch, capsys):
    (example,) = _blocks("yaml")
    (key, spec), = yaml.safe_load(example)["indicators"].items()
    assert key not in load_config()["indicators"], "the example is now built in; choose another"

    monkeypatch.chdir(tmp_path)
    Path("my_config.yaml").write_text(example, encoding="utf-8")
    assert core_indicators(load_config("my_config.yaml")) == core_indicators(load_config())
    _write_export(Path("export.txt"), spec["wonder"]["group_column"], spec["wonder"]["numerator_values"][0])

    ingest, run = _example_commands()
    main(ingest)
    assert "Categories counted as non-cases: ['No']" in capsys.readouterr().out
    tidy = pd.read_csv("tidy.csv")
    assert set(tidy["denominator"]) == {8000} and set(tidy["unknown"]) == {40}

    main(run)
    det = pd.read_csv("out/detections.csv", dtype={"geo_id": str})
    assert set(det["indicator"]) == {key} and len(det) == 30
    assert det.loc[det["level"] == "alert", "geo_id"].tolist() == ["90000"]
    assert not Path("out/report.html").exists()  # the guide says the bulletin leaves new indicators out


def test_every_setting_in_the_example_is_explained():
    (example,) = _blocks("yaml")
    (spec,) = yaml.safe_load(example)["indicators"].values()
    table = GUIDE[GUIDE.index("| Setting |"):GUIDE.index("Export the item from CDC WONDER")]
    explained = set(re.findall(r"`([a-z_.]+)`", "\n".join(r.split("|")[1] for r in table.splitlines() if "|" in r)))
    used = {k for k in spec if k != "wonder"} | {f"wonder.{k}" for k in spec["wonder"]}
    assert used <= explained
    known = {k for v in load_config()["indicators"].values()
             for k in [*v, *(f"wonder.{w}" for w in v["wonder"])]}
    assert explained <= known


def test_files_listed_for_a_new_indicator_name_every_added_indicator():
    section = GUIDE[GUIDE.index("### What adding it to the tool takes"):GUIDE.index("## Change the code")]
    files = re.findall(r"\]\(([^)]+)\)", section) + re.findall(r"`(tests/[^`]+)`", section)
    added = [k for k, v in load_config()["indicators"].items() if v.get("set") == "more"]
    for name in files:
        text = (ROOT / name).read_text(encoding="utf-8")
        if name == "docs/indicators.md":  # uses labels, not keys
            continue
        assert [k for k in added if k not in text] == [], name
