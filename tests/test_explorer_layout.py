"""Layout rules in the explorer's stylesheet that keep it usable on a phone.

A <select> is as wide as its longest option unless told otherwise, so one long
option (the States tab's "Added maternal and child health measures (new, not yet
validated)") made the whole page 528 px wide on a 390 px phone and scroll
sideways. Every select must be allowed to shrink to its container, and the
filter labels that hold them must too.
"""

import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app.html"


def _style():
    html = APP.read_text(encoding="utf-8")
    css = re.search(r"<style>(.*?)</style>", html, re.S).group(1)
    # Screen rules only: drop the print block, whose own select rule is not for phones.
    return re.sub(r"@media print \{.*", "", css, flags=re.S)


def _rule(css, selector):
    found = re.findall(r"(?m)^" + re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert found, f"no rule for {selector!r} in app.html"
    return " ".join(found)


def test_selects_shrink_to_the_screen():
    assert re.search(r"max-width:\s*100%", _rule(_style(), "select"))


def test_filter_labels_shrink_to_the_screen():
    rule = _rule(_style(), ".filters label")
    assert re.search(r"max-width:\s*100%", rule)
    assert re.search(r"min-width:\s*0", rule)


def test_long_options_exist_that_need_it():
    # The rule matters because some options are wider than a phone; if they are
    # shortened later the test above still guards new ones.
    html = APP.read_text(encoding="utf-8")
    options = re.findall(r"<option[^>]*>([^<]+)</option>", html)
    assert max(map(len, options)) > 40
