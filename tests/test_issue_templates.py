"""The GitHub issue forms are valid, and agree with the contributing guide and the indicator list.

GitHub silently drops a form it cannot read, so the rules it applies are checked here.
"""

import re
from pathlib import Path

import pytest
import yaml
from test_doc_links import anchors

from perinatal_ews.config import load_config

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / ".github" / "ISSUE_TEMPLATE"
FORMS = {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in FOLDER.glob("*.yml") if p.stem != "config"}
GUIDE = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
REPO = "https://github.com/karantejpal12/perinatal-ews"


def _fields(form: dict) -> dict:
    return {f["id"]: f for f in form["body"] if f["type"] != "markdown"}


@pytest.mark.parametrize("name", sorted(FORMS))
def test_form_follows_the_rules_github_applies(name):
    form = FORMS[name]
    assert set(form) == {"name", "description", "title", "labels", "body"}
    assert set(form["labels"]) <= {"bug", "enhancement", "question"}  # labels that exist in the repository
    inputs = [f for f in form["body"] if f["type"] != "markdown"]
    ids = [f["id"] for f in inputs]
    labels = [f["attributes"]["label"] for f in inputs]
    assert len(set(ids)) == len(ids) and len(set(labels)) == len(labels)
    assert all(re.fullmatch(r"[A-Za-z0-9_-]+", i) for i in ids)
    for field in form["body"]:
        attributes = field["attributes"]
        assert set(field) <= {"type", "id", "attributes", "validations"}
        if field["type"] == "markdown":
            assert attributes["value"].strip()
        elif field["type"] == "dropdown":
            options = attributes["options"]
            assert all(isinstance(o, str) for o in options) and len(set(options)) == len(options)
            assert "None" not in options  # reserved by GitHub
        elif field["type"] == "checkboxes":
            assert all(set(o) <= {"label", "required"} for o in attributes["options"])
        else:
            assert field["type"] in {"input", "textarea"}
            assert set(attributes) <= {"label", "description", "placeholder", "value", "render"}


@pytest.mark.parametrize("name", sorted(FORMS))
def test_form_requires_confirming_there_is_no_confidential_data(name):
    (option,) = _fields(FORMS[name])["confidential"]["attributes"]["options"]
    assert option["required"] is True
    assert "individual patient or birth" in option["label"] and "small counts" in option["label"]


def test_data_form_lists_every_indicator():
    options = _fields(FORMS["data-question"])["indicator"]["attributes"]["options"]
    assert options == [v["label"] for v in load_config()["indicators"].values()] + ["Other or not sure"]


def test_indicator_form_asks_the_questions_in_the_guide():
    section = GUIDE[GUIDE.index("## Propose an indicator"):GUIDE.index("### Try it on your own export")]
    questions = re.findall(r"^\d\. \*\*(.+?)\*\*", section, re.M)
    fields = [f for f in FORMS["indicator-request"]["body"] if f["type"] == "textarea"]
    assert len(questions) == 4
    assert [f["attributes"]["label"] for f in fields] == questions


def test_guide_links_to_every_form():
    linked = re.findall(re.escape(REPO) + r"/issues/new\?template=([\w-]+)\.yml", GUIDE)
    assert sorted(linked) == sorted(FORMS) == ["bug-report", "data-question", "indicator-request"]


def test_links_in_the_forms_point_to_files_and_headings_that_exist():
    text = "\n".join(p.read_text(encoding="utf-8") for p in sorted(FOLDER.glob("*.yml")))
    links = re.findall(re.escape(REPO) + r"/blob/main/([^\s)#]+)(?:#([\w-]+))?", text)
    assert len(links) >= 5
    for path, anchor in links:
        assert (ROOT / path).exists(), path
        assert not anchor or anchor in anchors(ROOT / path), f"{path}#{anchor}"
