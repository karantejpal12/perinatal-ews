"""The frequently asked questions page agrees with the code and is easy to find.

Links in docs/faq.md are checked by test_doc_links.py; this file checks the
thresholds, commands and structure the answers describe.
"""

import csv
import json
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


# Part 2: the explorer and the AI assistant.

APP = ROOT / "app.html"
TOOLS_JS = ROOT / "js" / "ews-tools.js"
ASSISTANT_JS = ROOT / "js" / "assistant.js"


def _explorer() -> dict:
    return json.loads((ROOT / "results" / "2024" / "explorer.json").read_text(encoding="utf-8"))


def test_every_map_option_is_explained():
    """Each option in the explorer's "Map shows" list is named in the answer."""
    html = APP.read_text(encoding="utf-8")
    select = html[html.index('<select id="m-metric">'):]
    select = select[: select.index("</select>")]
    options = re.findall(r"<option[^>]*>([^<]+)</option>", select)
    groups = re.findall(r'<optgroup label="([^"]+)"', select)
    assert len(options) >= 8
    answer = _answer("What do the map options show?")
    for option in options:
        name = re.sub(r"\s*\((?:outlook|\d{4}–\d{4})\)$", "", option)
        assert name in answer, f"map option not explained: {option!r}"
    for group in groups:
        assert group.split(" (")[0] in answer, f"map group not named: {group!r}"


def test_map_answer_matches_the_published_years_and_counts():
    D = _explorer()
    answer = _answer("What do the map options show?")
    p = D["persistent"]
    assert f"from {p['window_start']} to {p['window_end']}" in answer
    assert f"the {len(D['counties'])} counties" in answer
    assert f"{D['forecast_year']} forecast, by county" in answer


def test_forecast_calibration_figures_match_the_results():
    D = _explorer()
    heading = f'What does the "chance of a {D["forecast_year"]} flag" mean?'
    answer = _answer(heading)
    rows = list(csv.DictReader((ROOT / "results" / "2024" / "forecast_calibration.csv").open()))
    top = rows[-1]
    assert f"the average prediction was {100 * float(top['mean_predicted']):.1f}%" in answer
    assert f"and {100 * float(top['observed_rate']):.1f}% were flagged" in answer
    gaps = [100 * (float(r["observed_rate"]) - float(r["mean_predicted"])) for r in rows[:-1]]
    assert all(0.5 <= g <= 2.5 for g in gaps), gaps  # "under-predicted by 1 to 2 percentage points"


def test_outlook_backtest_figures_match_the_results():
    bt = json.loads((ROOT / "results" / "latest" / "outlook_backtest.json").read_text(encoding="utf-8"))
    answer = _answer("What is the outlook, and why can it differ from the status so far?")
    assert f"{bt['years'][0]}–{bt['years'][-1]}" in answer
    assert f"{100 * bt['interval80_coverage']:.1f}% of the time" in answer
    assert bt["months_known"] == 9 and "January to September" in answer


def test_figure_check_answer_matches_the_code():
    answer = _answer("How does the AI assistant check its figures?")
    tools = TOOLS_JS.read_text(encoding="utf-8")
    # Whole numbers up to N are skipped, and values are rounded to 0..3 decimals.
    skipped = int(re.search(r"Number\.isInteger\(n\) && \(n <= (\d+)", tools).group(1))
    assert f"whole numbers up to {skipped} are not checked" in answer
    decimals = re.search(r"for \(const d of \[([\d, ]+)\]\)", tools).group(1).split(",")
    assert f"rounded to {decimals[0].strip()} to {decimals[-1].strip()} decimals" in answer
    assert "v * 100" in tools and "as a percentage" in answer
    n_tools = len(re.findall(r"^\| `[a-z_]+` \|", (ROOT / "docs" / "ai_assistant.md").read_text(encoding="utf-8"), re.M))
    words = {6: "six", 7: "seven", 8: "eight"}
    assert f"{words[n_tools]} data tools" in answer


def test_api_key_answers_match_the_code():
    html = APP.read_text(encoding="utf-8")
    js = ASSISTANT_JS.read_text(encoding="utf-8")
    where = _answer("Where does my API key go?")
    assert "fetch('https://api.anthropic.com/" in js and "`api.anthropic.com`" in where
    # Kept for the tab (sessionStorage); remembered on the device only when ticked; removed from both.
    assert "sessionStorage.setItem('ews_key'" in js and "if (remember) localStorage.setItem('ews_key'" in js
    assert "sessionStorage.removeItem('ews_key'); localStorage.removeItem('ews_key')" in js
    for label in ("Remember on this device", "Remove key"):
        assert label in html and f'"{label}"' in where
    need = _answer("Do I need an API key?")
    tabs = re.findall(r'role="tab"[^>]*>([^<]+)</button>', html)
    assert "Ask AI" in tabs and "Run on your data" in tabs
    assert "Only for the Ask AI tab" in need and '"Run on your data"' in need


def test_colour_blindness_answer_matches_the_code():
    answer = _answer("Can I read the map with colour blindness?")
    tools = TOOLS_JS.read_text(encoding="utf-8")
    tests_js = (ROOT / "tests" / "js" / "ews-tools.test.js").read_text(encoding="utf-8")
    # The threshold quoted is the one the JavaScript test enforces.
    threshold = int(re.search(r"assert\.ok\(d >= (\d+),", tests_js).group(1))
    assert f"ΔE of at least {threshold}" in answer
    for vision in ("protanopia", "deuteranopia", "tritanopia"):
        assert vision in answer and f"{vision}: [[" in tests_js
    # County types use the Okabe-Ito colours (without black).
    types = re.search(r"types: \[([^\]]+)\]", tools).group(1)
    okabe_ito = {"#0072b2", "#e69f00", "#56b4e9", "#009e73", "#d55e00", "#cc79a7", "#f0e442"}
    assert okabe_ito <= set(re.findall(r"#[0-9a-f]{6}", types)) and "Okabe-Ito" in answer
    assert "light and dark mode" in answer and "'light', 'dark'" in tests_js
