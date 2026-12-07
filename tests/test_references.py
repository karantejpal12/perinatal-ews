"""Every author-year citation in the methodology and the ML methods page has an entry
in the methodology's reference list, and every dated entry there is cited.

Citations are written "Brown et al. (2020)", "(Gilbert et al., 2022)", "(Newcombe, 1998)"
or "(Benjamini and Hochberg, 1995)"; several can share brackets, separated by semicolons.
A reference entry is matched by its first author's surname and its year.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METHODOLOGY = ROOT / "docs" / "methodology.md"
CITING = [METHODOLOGY, ROOT / "docs" / "ml_methods.md"]

SURNAME = r"[A-Z][A-Za-z'\-]+"
CITATION = re.compile(
    rf"\b({SURNAME})(?: et al\.| and {SURNAME})?(?:,\s*|\s+\()((?:19|20)\d\d)(?![\d–-])"
)  # a year range such as "2020–2024" is not a citation


def _reference_section(text: str) -> str:
    start = text.index("## References")
    end = text.find("\n## ", start + 1)
    return text[start:] if end == -1 else text[start:end]


def _body(text: str) -> str:
    return text[: text.index("## References")] if "## References" in text else text


def references() -> set[tuple[str, str]]:
    section = _reference_section(METHODOLOGY.read_text(encoding="utf-8"))
    out = set()
    for line in section.splitlines():
        m = re.match(rf"^- ({SURNAME})\b", line)
        if not m:
            continue
        # the year is the last four-digit year before the volume or page numbers
        years = re.findall(r"(?<![\d–-])((?:19|20)\d\d)(?=[;.:]|\s*$)", line)
        if years:
            out.add((m.group(1), years[-1]))
    return out


def citations(path: Path) -> set[tuple[str, str]]:
    return set(CITATION.findall(_body(path.read_text(encoding="utf-8"))))


def test_reference_list_parses():
    refs = references()
    assert ("Benjamini", "1995") in refs
    assert ("Vovk", "2015") in refs and ("Vovk", "2005") in refs
    assert len(refs) >= 20


def test_every_citation_has_a_reference():
    refs = references()
    missing = {
        f"{path.name}: {name} {year}"
        for path in CITING
        for name, year in citations(path)
        if (name, year) not in refs
    }
    assert not missing, f"cited but not in methodology.md#references: {sorted(missing)}"


def test_every_dated_reference_is_cited():
    cited = set().union(*(citations(p) for p in CITING))
    uncited = sorted(f"{n} {y}" for n, y in references() - cited)
    assert not uncited, f"listed in methodology.md#references but never cited: {uncited}"


def test_methods_named_in_the_roadmap_are_referenced():
    """Empirical Bayes, false discovery rate, conformal prediction, Isolation Forest, k-means."""
    refs = {name for name, _ in references()}
    assert {"Clayton", "Marshall"} <= refs  # empirical Bayes
    assert "Benjamini" in refs  # false discovery rate
    assert {"Vovk", "Lei"} <= refs  # conformal prediction
    assert "Liu" in refs  # Isolation Forest
    assert {"Lloyd", "Arthur"} <= refs  # k-means
