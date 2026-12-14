"""Monthly state-level updates from CDC provisional birth data.

Final natality data arrive about nine months after a year ends (2024 final data
were added to CDC WONDER in September 2025). CDC also publishes provisional
natality data (CDC WONDER database D192), updated near the end of each month
with births through the previous month. Provisional data are available by
state, not by county. This module turns a monthly download into "this year so
far" results for every state and records exactly how current the data are.

Method
- Year-to-date detection compares January to month *m* of the current year
  with January to *m* of the baseline years, so seasonal patterns cancel out
  and the standard detection method is used unchanged.
- Earlier years come from final data (a fixed file of final state counts for
  each January-to-*m* window, 2016-2022); 2023 onwards come from the
  provisional database, which marks 2023-2024 as final and later years as
  provisional.
- The latest month is used only if it looks complete: its births, relative to
  the same month a year earlier, must be at least 97% of the typical ratio for
  earlier months of the year. Otherwise it is left out and the window ends a
  month earlier. CDC notes that the most recent months are the least complete.
- The latest full year that only has provisional data (for example 2025) is
  also scored as a whole year.
- By mother's race, the current year so far is compared with the same months
  of the three previous years combined (rate ratio, 95% CI), reporting small
  groups through combined groups as in pooling.py.
- Indicators that are counts per population (``model: count`` in the config,
  for example teen births per female aged 15-19) get exact Poisson (gamma)
  intervals and a Poisson rate-ratio variance in the comparison by race, and
  are listed in ``count_indicators`` in the metadata so the explorer shows
  them per 1,000 population. Files without such indicators are unchanged.
  Their downloads carry an annual population; for January to *m* it is
  scaled to person-time (population x m / 12), so year-so-far rates are per
  year and the full-year outlook has a population for the remaining months.
"""
from __future__ import annotations

import calendar
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from .detect import detect, indicator_model
from .pooling import STATE_NAMES, add_combined_groups, choose_reported
from .schema import TOTAL_SUBGROUP, validate

FIPS_TO_ABBR = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO", "09": "CT", "10": "DE", "11": "DC",
    "12": "FL", "13": "GA", "15": "HI", "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS", "21": "KY",
    "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN", "28": "MS", "29": "MO", "30": "MT",
    "31": "NE", "32": "NV", "33": "NH", "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH",
    "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD", "47": "TN", "48": "TX", "49": "UT",
    "50": "VT", "51": "VA", "53": "WA", "54": "WV", "55": "WI", "56": "WY",
}


def month_name(m: int) -> str:
    """English name of month `m` (1-12), as used in the year-so-far label ("January–August 2026").

    Raises IndexError for a number above 12; 0 gives an empty string, as in `calendar.month_name`.

    >>> month_name(8)
    'August'
    """
    return calendar.month_name[int(m)]


def choose_months(monthly_births: pd.DataFrame, threshold: float = 0.97) -> dict:
    """Decide how many months of the current year to use.

    The current year is the latest year in `monthly_births` with any births. Its latest month
    is kept only if it looks complete: its births divided by the same month a year earlier must
    be at least `threshold` times the typical ratio (the median over the year's earlier months;
    1 when there are none). If last year's figure for that month is missing, completeness cannot
    be judged and the month is left out. CDC notes that the most recent months are the least
    complete.

    Parameters
    ----------
    monthly_births:
        National births with columns ``year``, ``month`` and ``births``, for the current and
        the previous year. Months with zero births are treated as not yet available.
    threshold:
        Completeness needed to keep the latest month (default 0.97).

    Returns
    -------
    dict
        ``ytd_year`` (the current year), ``latest_month_available`` (``"YYYY-MM"``, the latest
        month with births), ``latest_month`` (its number), ``latest_month_completeness`` (the
        ratio above, rounded to 4 places; None when it cannot be judged),
        ``excluded_latest_month`` (True when the latest month is left out) and
        ``ytd_through_month`` (*m*, the last month used). `run_latest` reads these from its
        `meta` argument.

    Raises
    ------
    ValueError
        If no complete month remains (only January is available and it looks incomplete), or
        if a month from January to *m* has no births, which would make every year-so-far total
        incomplete.

    Examples
    --------
    July is at 80% of the usual ratio to the year before, so the window ends in June:

    >>> mb = pd.DataFrame({"year": [2025] * 7 + [2026] * 7, "month": list(range(1, 8)) * 2,
    ...                    "births": [300] * 7 + [294] * 6 + [240]})
    >>> c = choose_months(mb)
    >>> c["latest_month_available"], c["latest_month_completeness"], c["ytd_through_month"]
    ('2026-07', 0.8163, 6)
    """
    mb = monthly_births[monthly_births["births"] > 0]
    year = int(mb["year"].max())
    cur = mb[mb["year"] == year].set_index("month")["births"]
    prev = mb[mb["year"] == year - 1].set_index("month")["births"]
    latest = int(cur.index.max())
    ratios = (cur / prev).dropna()
    typical = float(ratios.drop(latest, errors="ignore").median()) if len(ratios) > 1 else 1.0
    completeness = float(ratios.get(latest, np.nan) / typical) if typical else np.nan
    use_latest = bool(np.isfinite(completeness) and completeness >= threshold)
    m = latest if use_latest else latest - 1
    if m < 1:
        raise ValueError(f"Only {year}-{latest:02d} is available and it looks incomplete "
                         f"(completeness {completeness:.2f}); there is no complete month of {year} to compare yet.")
    gaps = [k for k in range(1, m + 1) if k not in cur.index]
    if gaps:
        raise ValueError(f"National births for {year} are missing month(s) {', '.join(map(str, gaps))} within "
                         f"January-{m}; the year-to-date totals would be incomplete. Re-download the monthly births.")
    return {"ytd_year": year, "latest_month_available": f"{year}-{latest:02d}", "latest_month": latest,
            "latest_month_completeness": round(completeness, 4) if np.isfinite(completeness) else None,
            "excluded_latest_month": not use_latest, "ytd_through_month": m}


def _states(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d["state_fips"] = d["state_fips"].astype(str).str.zfill(2)
    d = d[d["state_fips"].isin(FIPS_TO_ABBR)]
    d["state"] = d["state_fips"].map(FIPS_TO_ABBR)
    d["geo_id"] = d["state"]
    d["geo_name"] = d["state"].map(STATE_NAMES)
    return d


def count_indicators(config: dict) -> list[str]:
    """Indicators in the config that are counts per population (``model: count``), in config order.

    Every other indicator is a share of births. Raises ValueError for an unknown ``model`` value
    (see `perinatal_ews.detect.indicator_model`).

    >>> count_indicators({"indicators": {"preterm_birth": {}, "teen_birth": {"model": "count"}}})
    ['teen_birth']
    """
    return [k for k, spec in config.get("indicators", {}).items() if indicator_model(spec) == "count"]


def person_time(t: pd.DataFrame, m: int, count_indicators=()) -> pd.DataFrame:
    """Year-so-far denominators of counts per population as person-time: population times m / 12.

    Downloads give count indicators an annual population (for example females aged 15-19) in both the
    year-so-far and full-year files. Scaling it to the months covered gives January-m rates per year,
    comparable with full-year rates, and leaves the remaining months a population of their own, which
    the full-year outlook needs. Shares of births are returned unchanged.

    Parameters
    ----------
    t:
        A tidy table with ``indicator`` and ``denominator`` columns.
    m:
        Months covered, January to `m` (1-12); ValueError otherwise.
    count_indicators:
        Indicators whose denominators are scaled; see `count_indicators`.

    Returns
    -------
    pandas.DataFrame
        A copy of `t` with float denominators, scaled by ``m / 12`` for the count indicators;
        `t` itself when there are none.

    Examples
    --------
    >>> t = pd.DataFrame({"indicator": ["teen_birth", "preterm_birth"],
    ...                   "numerator": [90, 400], "denominator": [12000, 4000]})
    >>> person_time(t, 6, ["teen_birth"])["denominator"].tolist()
    [6000.0, 4000.0]
    """
    if not 1 <= int(m) <= 12:
        raise ValueError(f"months covered must be 1-12, got {m}")
    count = t["indicator"].isin(list(count_indicators))
    if not count.any():
        return t
    t = t.copy()
    t["denominator"] = pd.to_numeric(t["denominator"], errors="coerce").astype(float)
    t.loc[count, "denominator"] = t.loc[count, "denominator"] * int(m) / 12
    return t


def build_tidy(provisional: pd.DataFrame, baseline: pd.DataFrame, m: int, kind: str = "ytd",
               subgroup: str = TOTAL_SUBGROUP, count_indicators=()) -> tuple[pd.DataFrame, list[int]]:
    """State tidy table for January-m (kind='ytd') or full years (kind='full').

    Joins final baseline counts with provisional counts. A year present in the provisional
    file is taken from there only, so a year is never counted twice. State FIPS codes not in
    `FIPS_TO_ABBR` (territories, "Unknown") are dropped.

    Parameters
    ----------
    provisional:
        Provisional counts with ``series`` (``"prov_ytd"`` for January to *m*, ``"prov_full"``
        for whole years), ``state_fips``, ``year``, ``indicator``, ``subgroup``, ``numerator``
        and ``denominator``. With kind='full', the current year's ``prov_full`` rows cover only
        the months available, so callers keep only the full years (as `run_latest` does).
    baseline:
        Final counts with ``state_fips``, ``year``, ``indicator``, ``subgroup``,
        ``through_month`` (the window is January to that month), ``numerator`` and
        ``denominator``. Rows with ``through_month`` equal to `m` (kind='ytd') or 12
        (kind='full') are used.
    m:
        The last month of the year-so-far window (``ytd_through_month``).
    kind:
        ``"ytd"`` (default) or ``"full"``.
    subgroup:
        The subgroup to keep (default ``"All"``, the state total).
    count_indicators:
        Counts per population; they may have rates above 1, and for kind='ytd' their annual
        populations are scaled to person-time for January to *m* (see `person_time`).

    Returns
    -------
    tuple[pandas.DataFrame, list[int]]
        The tidy table, with columns ``geo_id`` and ``state`` (both the state postal code),
        ``geo_name`` (the state name), ``year``, ``indicator``, ``subgroup``, ``numerator`` and
        ``denominator``, checked by `perinatal_ews.schema.validate`; and the sorted years taken
        from the final baseline file.

    Examples
    --------
    2022 is in both files, so the provisional count is used:

    >>> base = pd.DataFrame({"state_fips": "13", "year": [2021, 2022], "indicator": "preterm_birth",
    ...                      "subgroup": "All", "through_month": 6, "numerator": [50, 55],
    ...                      "denominator": [500, 510]})
    >>> prov = pd.DataFrame({"series": "prov_ytd", "state_fips": "13", "year": [2022, 2023],
    ...                      "indicator": "preterm_birth", "subgroup": "All",
    ...                      "numerator": [56, 60], "denominator": [512, 520]})
    >>> t, final_years = build_tidy(prov, base, 6)
    >>> t[["geo_id", "geo_name", "year", "numerator"]]
      geo_id geo_name  year  numerator
    0     GA  Georgia  2021         50
    1     GA  Georgia  2022         56
    2     GA  Georgia  2023         60
    >>> final_years
    [2021]
    """
    p = _states(provisional)
    p = p[(p["series"] == f"prov_{kind}") & (p["subgroup"] == subgroup)]
    b = _states(baseline)
    b = b[(b["through_month"] == (m if kind == "ytd" else 12)) & (b["subgroup"] == subgroup)]
    b = b[~b["year"].isin(p["year"].unique())]
    cols = ["geo_id", "geo_name", "state", "year", "indicator", "subgroup", "numerator", "denominator"]
    t = pd.concat([b[cols], p[cols]], ignore_index=True)
    if kind == "ytd":
        t = person_time(t, m, count_indicators)
    return validate(t, count_indicators=count_indicators), sorted(int(y) for y in b["year"].unique())


def compare_to_recent(provisional: pd.DataFrame, year: int, reference_years: list[int], min_events: int = 20,
                      combine: dict | None = None, count_indicators=(), months: int | None = None) -> pd.DataFrame:
    """Current year so far vs the same months of reference years combined, by state, group and indicator.

    This is a comparison with recent years, not a change alert: there is no expected rate and
    no false-discovery control. Combined groups are added year by year with
    `perinatal_ews.pooling.add_combined_groups`, and small groups are reported through them
    with `perinatal_ews.pooling.choose_reported`.

    Parameters
    ----------
    provisional:
        Provisional counts as for `build_tidy`; only the ``"prov_ytd"`` rows are used, for
        every subgroup (including ``"All"``).
    year:
        The current year.
    reference_years:
        The years combined as the reference (`run_latest` uses the three previous years). The
        reference counts are missing unless every one of these years has a count.
    min_events:
        Events needed for the current count to be "reliable" (default 20); the reference must
        also have at least this many for a rate ratio.
    combine:
        Combined-group label mapped to its member subgroups; defaults to
        `perinatal_ews.pooling.DEFAULT_COMBINE`.
    count_indicators:
        Counts per population. They get exact Poisson (gamma) intervals instead of Wilson
        intervals, and their rate ratio's log variance is 1/events + 1/reference events (no
        binomial terms).
    months:
        January to this month. If given, the annual populations of count indicators are scaled
        to person-time as in `build_tidy`, so rates are per year; rate ratios do not depend on
        it.

    Returns
    -------
    pandas.DataFrame
        One row per state, indicator and group in `year`, with columns ``geo_id``,
        ``geo_name``, ``state``, ``year``, ``indicator``, ``subgroup``, ``numerator``,
        ``denominator`` (January to *m* of `year`), ``ref_num``, ``ref_den`` (the reference
        years summed), ``ref_years`` (reference years with a row), ``rate``, ``ci_low``,
        ``ci_high`` (95% interval), ``ref_rate``, ``status`` ("reliable", "unreliable (<20
        events)" or "suppressed or missing"), ``rate_ratio``, ``rr_low``, ``rr_high`` (95%,
        on the log scale; missing unless ``status`` is reliable and ``ref_num`` is at least
        `min_events`), ``change`` ("higher" or "lower" when the interval excludes 1, "no clear
        change", or "not compared"), ``window`` (`year` as text), ``combined_from`` and
        ``report_as``. Each is defined in docs/data_dictionary.md (``state_race_ytd.csv``).

    Examples
    --------
    >>> prov = pd.DataFrame({"series": "prov_ytd", "state_fips": "15", "subgroup": "All",
    ...                      "indicator": "preterm_birth", "year": [2023, 2024, 2025, 2026],
    ...                      "numerator": [100, 100, 100, 130], "denominator": 1000})
    >>> r = compare_to_recent(prov, 2026, [2023, 2024, 2025]).iloc[0]
    >>> r["geo_id"], round(float(r["rate_ratio"]), 2), r["change"], r["report_as"]
    ('HI', 1.3, 'higher', 'All')
    """
    from .indicators import poisson_rate_interval, wilson_interval

    p = _states(provisional)
    p = p[p["series"] == "prov_ytd"]
    cols = ["geo_id", "geo_name", "state", "year", "indicator", "subgroup", "numerator", "denominator"]
    t = p[cols] if months is None else person_time(p[cols], months, count_indicators)
    t = add_combined_groups(t, combine)
    cur = t[t["year"] == year]
    ref = t[t["year"].isin(reference_years)]
    rg = ref.groupby(["geo_id", "geo_name", "state", "indicator", "subgroup"]).agg(
        ref_num=("numerator", lambda s: s.sum() if s.notna().all() else np.nan),
        ref_den=("denominator", lambda s: s.sum() if s.notna().all() else np.nan),
        ref_years=("year", "nunique")).reset_index()
    rg.loc[rg["ref_years"] < len(reference_years), ["ref_num", "ref_den"]] = np.nan
    c = cur.merge(rg, on=["geo_id", "geo_name", "state", "indicator", "subgroup"], how="left")
    c["rate"] = c["numerator"] / c["denominator"]
    c["ci_low"], c["ci_high"] = wilson_interval(c["numerator"], c["denominator"])
    count = c["indicator"].isin(list(count_indicators)).to_numpy()
    if count.any():
        lo, hi = poisson_rate_interval(c.loc[count, "numerator"], c.loc[count, "denominator"])
        c.loc[count, "ci_low"], c.loc[count, "ci_high"] = lo, hi
    c["ref_rate"] = c["ref_num"] / c["ref_den"]
    c["status"] = np.where(c["numerator"].isna(), "suppressed or missing",
                           np.where(c["numerator"] < min_events, f"unreliable (<{min_events} events)", "reliable"))
    ok = (c["status"] == "reliable") & (c["ref_num"] >= min_events)
    c["rate_ratio"] = np.where(ok, c["rate"] / c["ref_rate"], np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        binom = 1 / c["numerator"] - 1 / c["denominator"] + 1 / c["ref_num"] - 1 / c["ref_den"]
        se = np.sqrt(np.where(count, 1 / c["numerator"] + 1 / c["ref_num"], binom))
    c["rr_low"] = np.where(ok, c["rate_ratio"] * np.exp(-1.96 * se), np.nan)
    c["rr_high"] = np.where(ok, c["rate_ratio"] * np.exp(1.96 * se), np.nan)
    c["change"] = np.where(~ok, "not compared", np.where(c["rr_low"] > 1, "higher",
                                                          np.where(c["rr_high"] < 1, "lower", "no clear change")))
    c["window"] = str(year)
    c = choose_reported(c.rename(columns={}), combine)
    return c


def run_latest(provisional: pd.DataFrame, baseline: pd.DataFrame, meta: dict, config: dict,
               out: str | Path) -> dict:
    """Year-to-date and full-year provisional detection for states, race comparison and metadata.

    Parameters
    ----------
    provisional, baseline:
        Provisional and final state counts, as for `build_tidy` and `compare_to_recent`.
    meta:
        What the download recorded: ``ytd_year``, ``ytd_through_month`` and
        ``latest_month_available`` (required; usually from `choose_months`), and optionally
        ``latest_month_completeness``, ``excluded_latest_month``, ``provisional_years`` (years
        that are still provisional, for example ``[2025, 2026]``), ``fetched_at`` (date of the
        download; defaults to today) and ``sources``.
    config:
        The detection configuration (see `perinatal_ews.config.load_config`); its indicators
        with ``model: count`` are handled as in `count_indicators`.
    out:
        Folder to write to; created if needed.

    Writes
    ------
    ``state_detections_ytd.csv`` (`perinatal_ews.detect.detect` on January to *m* of every
    year, scored for ``ytd_year``); ``state_detections_YYYY_provisional.csv`` for the latest
    provisional year before ``ytd_year``, scored as a whole year (not written when there is
    none); ``state_race_ytd.csv`` (`compare_to_recent` against the three previous years, state
    totals left out); and ``latest_meta.json`` (the metadata below). The files are described
    in docs/data_dictionary.md ("Year-so-far files").

    Returns
    -------
    dict
        ``ytd`` and ``ytd_tidy`` (the year-so-far detections and the table they were run on),
        ``full`` and ``full_year`` (the full-year detections and their year; only when written),
        ``race`` (the comparison by race) and ``meta``, the metadata written to
        ``latest_meta.json``: ``updated``, ``latest_month_available``,
        ``latest_month_completeness``, ``excluded_latest_month``, ``ytd_year``,
        ``ytd_through_month``, ``ytd_label`` (for example "January–August 2026"),
        ``final_years`` (the range of final years used, for example "2016–2024"),
        ``provisional_years``, ``full_year_provisional`` (None when no full year is scored),
        ``geography`` ("state"), ``states`` (states scored), ``counts`` (state-indicator
        ``alerts`` and ``watch`` flags in the year so far), ``sources`` and, only when the data
        include any, ``count_indicators``.
    """
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    m, year = int(meta["ytd_through_month"]), int(meta["ytd_year"])

    counts = count_indicators(config)
    ytd, final_years = build_tidy(provisional, baseline, m, "ytd", count_indicators=counts)
    prov_years = [int(y) for y in meta.get("provisional_years", [])]
    det_ytd = detect(ytd, config, target_year=year)
    det_ytd.to_csv(out / "state_detections_ytd.csv", index=False)
    result = {"ytd": det_ytd, "ytd_tidy": ytd}

    full_years = [y for y in prov_years if y < year]
    if full_years:
        fy = max(full_years)
        full, _ = build_tidy(provisional, baseline, m, "full", count_indicators=counts)
        full = full[full["year"] <= fy]
        det_full = detect(full, config, target_year=fy)
        det_full.to_csv(out / f"state_detections_{fy}_provisional.csv", index=False)
        result["full"], result["full_year"] = det_full, fy

    race = compare_to_recent(provisional, year, [year - 3, year - 2, year - 1], count_indicators=counts,
                             months=m)
    race = race[race["subgroup"] != TOTAL_SUBGROUP]
    race.to_csv(out / "state_race_ytd.csv", index=False)
    result["race"] = race

    tot = det_ytd[det_ytd["subgroup"] == TOTAL_SUBGROUP]
    latest = {
        "updated": meta.get("fetched_at", date.today().isoformat()),
        "latest_month_available": meta["latest_month_available"],
        "latest_month_completeness": meta.get("latest_month_completeness"),
        "excluded_latest_month": bool(meta.get("excluded_latest_month", False)),
        "ytd_year": year, "ytd_through_month": m,
        "ytd_label": f"January–{month_name(m)} {year}" if m > 1 else f"January {year}",
        "final_years": (lambda ys: f"{min(ys)}–{max(ys)}" if ys else "")(
            sorted(int(y) for y in ytd["year"].unique() if int(y) not in set(prov_years))),
        "provisional_years": prov_years,
        "full_year_provisional": result.get("full_year"),
        "geography": "state",
        "states": int(tot["geo_id"].nunique()),
        "counts": {"alerts": int((tot["level"] == "alert").sum()), "watch": int((tot["level"] == "watch").sum())},
        "sources": meta.get("sources", {}),
    }
    shown_counts = [k for k in counts if k in set(ytd["indicator"])]
    if shown_counts:                      # absent otherwise, so files without such indicators are unchanged
        latest["count_indicators"] = shown_counts
    (out / "latest_meta.json").write_text(json.dumps(latest, indent=2, default=str))
    result["meta"] = latest
    return result


def explorer_payload(result: dict) -> dict:
    """Compact per-state results for the web explorer (rates only where 10 or more events).

    Parameters
    ----------
    result:
        The dict returned by `run_latest`; it is not changed.

    Returns
    -------
    dict
        A copy of ``result["meta"]`` with ``states_data`` added, keyed by state postal code.
        Each state has ``ind``, keyed by indicator, with ``level``, ``rate``, ``expected`` (the
        expected rate), ``rr`` (observed ÷ expected) and ``births`` for the year so far, and
        ``full_year_level`` and ``full_year_rate`` when a full year was scored; and ``race``,
        keyed by indicator, a list of groups with ``g`` (the group), ``rate``, ``lo``, ``hi``,
        ``ref`` (the reference years' rate), ``rr``, ``change``, ``status`` and ``report``
        (the group to report, as ``report_as`` in `compare_to_recent`). Rates are rounded to 4
        places and ratios to 3. A state rate and its ``rr`` are None with fewer than 10 events;
        a group's ``rate``, ``lo`` and ``hi`` are None unless reliable, and ``ref`` also needs
        20 reference events. Missing values are None. The explorer's ``latest.json`` is built
        from this by ``scripts/update_latest.py``.
    """
    def r(x, nd=4):
        return None if x is None or pd.isna(x) else round(float(x), nd)

    meta = dict(result["meta"])
    states: dict = {}
    det = result["ytd"]
    for row in det[det["subgroup"] == TOTAL_SUBGROUP].itertuples():
        shown = row.observed >= 10
        states.setdefault(row.geo_id, {"ind": {}, "race": {}})["ind"][row.indicator] = {
            "level": row.level, "rate": r(row.rate) if shown else None, "expected": r(row.expected_rate),
            "rr": r(row.relative_risk, 3) if shown else None, "births": None if pd.isna(row.births) else int(row.births)}
    full = result.get("full")
    if full is not None:
        for row in full[full["subgroup"] == TOTAL_SUBGROUP].itertuples():
            e = states.setdefault(row.geo_id, {"ind": {}, "race": {}})["ind"].setdefault(row.indicator, {})
            e["full_year_level"] = row.level
            e["full_year_rate"] = r(row.rate) if row.observed >= 10 else None
    for row in result["race"].itertuples():
        ok = row.status == "reliable"
        states.setdefault(row.geo_id, {"ind": {}, "race": {}})["race"].setdefault(row.indicator, []).append({
            "g": row.subgroup, "rate": r(row.rate) if ok else None, "lo": r(row.ci_low) if ok else None,
            "hi": r(row.ci_high) if ok else None, "ref": r(row.ref_rate) if ok and row.ref_num >= 20 else None,
            "rr": r(row.rate_ratio, 3), "change": row.change, "status": row.status, "report": row.report_as})
    meta["states_data"] = states
    return meta
