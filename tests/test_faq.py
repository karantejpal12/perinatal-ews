"""The frequently asked questions page agrees with the code and is easy to find.

Links in docs/faq.md are checked by test_doc_links.py; this file checks the
thresholds, commands and structure the answers describe.
"""

import re
from pathlib import Path

from perinatal_ews import cli
from perinatal_ews.config import load_config

ROOT = Path(__file__).resolve().parents[1]
FAQ = ROOT / "docs" / "faq.md"


def _answer(question: str) -> str:
    text = FAQ.read_text(encoding="utf-8")
    start = text.index(f"### {question}\n")
    end = text.find("\n#", start + 1)
    return text[start:] if end == -1 else text[start:end]


def _number(text: str, pattern: str) -> float:
    match = re.search(pattern, text)
    assert match, f"no match for {pattern!r}"
    return float(match.group(1))


def test_every_question_heading_is_a_question():
    headings = re.findall(r"^### (.+)$", FAQ.read_text(encoding="utf-8"), re.M)
    assert len(headings) >= 8
    assert all(h.endswith("?") for h in headings), headings
    assert len(set(headings)) == len(headings), "a question is asked twice"


def test_alert_and_watch_thresholds_match_the_config():
    det = load_config()["detection"]
    answer = _answer("What does an alert mean?")
    alert = answer.split("A watch flag", 1)[0]
    watch = answer.split("A watch flag", 1)[1]
    assert _number(alert, r"q-value of ([\d.]+) or less") == det["alert_q"]
    assert _number(alert, r"at least ([\d.]+) times expected") == det["min_relative_risk_alert"]
    assert _number(alert, r"at least (\d+) events") == det["min_numerator_reliable"]
    assert _number(watch, r"z of ([\d.]+) or more") == det["watch_z"]
    assert _number(watch, r"at least ([\d.]+) times expected") == det["min_relative_risk_watch"]
    assert _number(watch, r"at least (\d+) events") == det["min_numerator_shown"]


def test_commands_named_in_the_faq_exist():
    named = set(re.findall(r"`perinatal-ews ([a-z-]+)", FAQ.read_text(encoding="utf-8")))
    assert named
    source = Path(cli.__file__).read_text(encoding="utf-8")
    commands = set(re.findall(r'add_parser\(\s*"([a-z-]+)"', source))
    assert named <= commands, f"not commands: {sorted(named - commands)}"


def test_faq_is_linked_from_the_readme():
    assert "(docs/faq.md)" in (ROOT / "README.md").read_text(encoding="utf-8")
