r"""docs/data_dictionary.md matches the columns of the published results files it documents.

Each `## \`file.csv\`` section's table lists the file's columns in order; a change to a
file's columns, or a column added to or dropped from the page, fails here.
"""

import re
from pathlib import Path

import pandas as pd
import pytest

from perinatal_ews import config as cfgmod
from perinatal_ews import anomaly, detect, monitor, persistent, synthetic

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "docs" / "data_dictionary.md").read_text()
RESULTS = ROOT / "results" / "2024"


def documented() -> dict[str, list[str]]:
    """File name -> columns listed in its section's table, in order."""
    out = {}
    for m in re.finditer(r"^## `([^`]+)`\n(.*?)(?=^## |\Z)", PAGE, re.M | re.S):
        cols = re.findall(r"^\| `([^`]+)` \|", m.group(2), re.M)
        out[m.group(1)] = cols
    return out


DOCS = documented()


def test_page_documents_the_detection_files():
    assert {"detections.csv", "persistent_burden.csv", "data_quality.csv", "data_anomalies.csv",
            "distribution_drift.csv", "backtest.csv"} <= set(DOCS)
    for name, cols in DOCS.items():
        assert cols, f"{name}: no columns listed"
        assert len(cols) == len(set(cols)), f"{name}: a column is listed twice"


@pytest.mark.parametrize("name", sorted(DOCS))
def test_columns_match_published_file(name):
    path = RESULTS / name
    assert path.exists(), f"{name} is documented but not in results/2024"
    header = list(pd.read_csv(path, nrows=0).columns)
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
    }
    for name, frame in produced.items():
        assert list(frame.columns) == DOCS[name], name
