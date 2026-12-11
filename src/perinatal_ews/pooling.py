"""Small numbers: state-level analysis, multi-year pooling and combining small groups.

Many state maternal and child health teams work at state level and, when a
group is too small for a reliable estimate, pool several years or combine
related racial and ethnic groups. This module does the same, transparently:

- `to_state` aggregates county rows to state totals (or use state-level input
  directly, for example a CDC WONDER export grouped by state).
- `pooled_estimates` pools a window of years for every place, group and
  indicator. Years that are missing from the data, suppressed, or listed as
  unavailable (for example Hawaii PRAMS 2017-2018) are skipped and reported,
  never treated as zero. With `fill_window=True` the window reaches further
  back to collect the requested number of available years.
- `add_combined_groups` adds configured combined groups year by year, before
  pooling (or keeps combined groups requested directly from the source).
- `choose_reported` reports each estimate itself if reliable, otherwise the
  first reliable combined group it belongs to, labelled as combined, otherwise
  "insufficient data" rather than an unreliable number.
- `small_numbers_analysis` runs all of the above.
- `compare_windows` compares the latest pooled window with the one before it
  (rate ratio with a 95% confidence interval), only where both are reliable.

Indicators are shares of births by default (Wilson interval; rate-ratio
variance with the binomial terms). Indicators listed in `count_indicators`
(``model: count`` in the config, for example teen births per female aged
15-19) are counts per population: exact Poisson (gamma) intervals and a
rate-ratio variance of 1/a + 1/b.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .indicators import poisson_rate_interval, wilson_interval
from .schema import TOTAL_SUBGROUP

STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}

# Default combinations, in the order they are tried. They follow common federal reporting practice and
# work with CDC WONDER "Single Race 15" or "Single Race 6" groups; pass your own to follow local practice.
NHOPI_15 = ["Hawaiian", "Guamanian or Chamorro", "Samoan", "Other Pacific Islander"]
ASIAN_15 = ["Asian Indian", "Chinese", "Filipino", "Japanese", "Korean", "Vietnamese", "Other Asian"]
DEFAULT_COMBINE = {
    "Native Hawaiian or Other Pacific Islander (combined)": NHOPI_15,
    "Asian (combined)": ASIAN_15,
    "Asian or Pacific Islander (combined)": ASIAN_15 + NHOPI_15 + ["Asian", "Native Hawaiian or Other Pacific Islander"],
}


def to_state(tidy: pd.DataFrame) -> pd.DataFrame:
    """Sum county rows to states. A state-year is missing if any of its county rows is missing.

    Parameters
    ----------
    tidy:
        A table in the tidy schema (`perinatal_ews.schema`) with ``state``, ``year``,
        ``indicator``, ``subgroup``, ``numerator`` and ``denominator``; other columns (county
        ``geo_id`` and ``geo_name``, rates, context) are dropped. Each indicator and subgroup
        is summed separately.

    Returns
    -------
    pandas.DataFrame
        One row per state, year, indicator and subgroup, with columns ``geo_id``, ``geo_name``,
        ``state``, ``year``, ``indicator``, ``subgroup``, ``numerator`` and ``denominator``,
        followed by ``unknown`` and ``unknown_as_case`` when `tidy` has them. ``geo_id`` is the
        state code and ``geo_name`` the state name (the code itself if it is not a US state or
        DC). ``numerator`` is missing for a state-year if any of its county numerators is
        missing (a suppressed county hides its count, so the state total is unknown); the
        ``denominator`` is the sum of the counties that have one.

        If the table has the ``unknown`` column (births with the item unknown or not stated),
        it is summed too, and is missing for a state-year if any county's unknown count is
        missing, so the missing-data sensitivity check also runs at state level. The same
        applies to ``unknown_as_case``.

    Examples
    --------
    >>> counties = pd.DataFrame({
    ...     "geo_id": ["01001", "01003", "02020"], "geo_name": ["A", "B", "C"],
    ...     "state": ["AL", "AL", "AK"], "year": 2024, "indicator": "preterm",
    ...     "subgroup": "All", "numerator": [10.0, None, 7.0], "denominator": [100.0, 200.0, 80.0]})
    >>> to_state(counties)[["geo_id", "geo_name", "numerator", "denominator"]]
      geo_id geo_name  numerator  denominator
    0     AK   Alaska        7.0         80.0
    1     AL  Alabama        NaN        300.0
    """
    tidy = tidy.copy()
    extra = [c for c in ("unknown", "unknown_as_case") if c in tidy.columns]
    for c in extra:
        tidy[c] = pd.to_numeric(tidy[c], errors="coerce")
    sums = ["numerator", "denominator"] + extra
    g = tidy.groupby(["state", "year", "indicator", "subgroup"])
    out = g[sums].sum(min_count=1).reset_index()
    incomplete = g["numerator"].apply(lambda s: s.isna().any()).reset_index(drop=True)
    out.loc[incomplete.to_numpy(), "numerator"] = np.nan
    for c in extra:
        c_incomplete = g[c].apply(lambda s: s.isna().any()).reset_index(drop=True)
        out.loc[c_incomplete.to_numpy(), c] = np.nan
    out["geo_id"] = out["state"]
    out["geo_name"] = out["state"].map(STATE_NAMES).fillna(out["state"])
    return out[["geo_id", "geo_name", "state", "year", "indicator", "subgroup"] + sums]


def _windows(years: list[int], end_years: list[int], window: int, unavailable: set, fill_window: bool, max_span: int,
             first_year: int | None = None):
    for end in end_years:
        if fill_window:
            used, y = [], end
            while len(used) < window and end - y < max_span:
                if y in years and y not in unavailable:
                    used.append(y)
                y -= 1
            used = sorted(used)
            # With no year found, report the whole span searched (not before the data begin), so every
            # skipped year is listed rather than a one-year window that hides the earlier gaps.
            lowest = end - max_span + 1 if first_year is None else max(end - max_span + 1, first_year)
            start = used[0] if used else lowest
        else:
            start = end - window + 1
            used = [y for y in range(start, end + 1) if y in years and y not in unavailable]
        missing = [y for y in range(start, end + 1) if y not in used]
        yield end, start, used, missing


def pooled_estimates(tidy: pd.DataFrame, window: int = 3, unavailable_years: list[int] | None = None,
                     fill_window: bool = False, max_span: int = 6, min_years: int | None = None,
                     min_events: int = 20, count_indicators=None) -> pd.DataFrame:
    """Pooled rate per place, group, indicator and window. Suppressed or missing years are skipped and listed.

    Parameters
    ----------
    tidy:
        A tidy table with ``geo_id``, ``geo_name``, ``state``, ``year``, ``indicator``,
        ``subgroup``, ``numerator`` and ``denominator`` (missing where suppressed), for example
        from `to_state` or `add_combined_groups`. A year counts as having data for a place,
        group and indicator only when both its numerator and denominator are present.
    window:
        Years per window (default 3). Without `fill_window`, windows are consecutive calendar
        years and end in every year from the first year of the data plus ``window - 1`` to the
        last; with it, a window ends in every year from the data's ``window``-th year.
    unavailable_years:
        Years known not to be collected (for example a survey year); they are skipped and
        listed in ``years_unavailable`` rather than ``years_missing_or_suppressed``.
    fill_window:
        If true, reach further back from each end year, skipping years without data, until
        `window` years are found or `max_span` years have been searched.
    max_span:
        With `fill_window`, the most calendar years a window may span (default 6).
    min_years:
        Fewer years with data than this give no rate (status "too few years with data");
        defaults to ``window - 1`` (at least 1).
    min_events:
        Events needed for a rate to be "reliable" (default 20, the NCHS threshold); 10 to
        ``min_events - 1`` events are "unreliable", fewer than 10 "suppressed".
    count_indicators:
        Indicators that are counts per population (``model: count``); they get exact
        Poisson (gamma) intervals instead of Wilson intervals.

    Returns
    -------
    pandas.DataFrame
        One row per place, indicator, group and window, sorted by place, indicator, group and
        window end, with columns ``geo_id``, ``geo_name``, ``state``, ``indicator``,
        ``subgroup``, ``window`` (``"start-end"``), ``window_end``, ``years_used``,
        ``years_unavailable``, ``years_missing_or_suppressed`` (years as comma-separated
        text, empty when none), ``n_years``, ``numerator``, ``denominator``, ``rate``,
        ``ci_low``, ``ci_high`` and ``status``; each is defined in docs/data_dictionary.md
        (``pooled_estimates.csv``). Skipped years are never counted as zero. ``numerator``,
        ``denominator``, ``rate`` and the interval are missing when fewer than `min_years`
        years have data. An empty DataFrame (no columns) is returned when no window fits the
        data, for example fewer years than `window` without `fill_window`.

    Examples
    --------
    Three years of a group, the middle one suppressed:

    >>> t = pd.DataFrame({"geo_id": "AK", "geo_name": "Alaska", "state": "AK",
    ...                   "indicator": "preterm", "subgroup": "Samoan", "year": [2022, 2023, 2024],
    ...                   "numerator": [12.0, None, 15.0], "denominator": [100.0, 110.0, 120.0]})
    >>> r = pooled_estimates(t, window=3).iloc[0]
    >>> r["window"], r["years_used"], r["years_missing_or_suppressed"], float(r["numerator"]), r["status"]
    ('2022-2024', '2022,2024', '2023', 27.0, 'reliable')
    """
    unavailable = set(int(y) for y in (unavailable_years or []))
    min_years = min_years or max(1, window - 1)
    years = sorted(int(y) for y in tidy["year"].unique())
    ends = [y for y in years if y - window + 1 >= years[0]] if not fill_window else years[window - 1:]
    rows = []
    for (geo, name, st, ind, sub), g in tidy.groupby(["geo_id", "geo_name", "state", "indicator", "subgroup"]):
        g = g.set_index("year")
        have = [y for y in g.index if pd.notna(g.at[y, "numerator"]) and pd.notna(g.at[y, "denominator"])]
        for end, start, used, missing in _windows(have, ends, window, unavailable, fill_window, max_span,
                                                      first_year=years[0]):
            listed = [y for y in missing if y in unavailable]
            absent = [y for y in missing if y not in unavailable]
            n_used = len(used)
            num = float(g.loc[used, "numerator"].sum()) if used else np.nan
            den = float(g.loc[used, "denominator"].sum()) if used else np.nan
            rows.append({"geo_id": geo, "geo_name": name, "state": st, "indicator": ind, "subgroup": sub,
                         "window": f"{start}-{end}", "window_end": end, "years_used": ",".join(map(str, used)),
                         "years_unavailable": ",".join(map(str, listed)),
                         "years_missing_or_suppressed": ",".join(map(str, absent)),
                         "n_years": n_used, "numerator": num, "denominator": den})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    ok = out["n_years"] >= min_years
    out.loc[~ok, ["numerator", "denominator"]] = np.nan
    out["rate"] = out["numerator"] / out["denominator"]
    out["ci_low"], out["ci_high"] = wilson_interval(out["numerator"], out["denominator"])
    count = out["indicator"].isin(set(count_indicators or []))
    if count.any():
        lo, hi = poisson_rate_interval(out.loc[count, "numerator"], out.loc[count, "denominator"])
        out.loc[count, "ci_low"], out.loc[count, "ci_high"] = lo, hi
    out["status"] = np.select(
        [~ok, out["numerator"] < 10, out["numerator"] < min_events],
        [f"too few years with data (<{min_years})", "suppressed (<10 events)", f"unreliable (<{min_events} events)"],
        default="reliable")
    return out


def add_combined_groups(tidy: pd.DataFrame, combine: dict | None = None) -> pd.DataFrame:
    """Add combined-group rows, year by year, before pooling.

    For each year, a combined group's count is the sum of its members' counts.
    If any member's count is suppressed or missing that year, the combined count
    is missing too (a suppressed cell hides a value from 1 to 9, so the sum is
    unknown). Combined groups already present in the data, for example requested
    directly from CDC WONDER, are kept as they are and not recomputed.

    Parameters
    ----------
    tidy:
        A tidy table with ``geo_id``, ``geo_name``, ``state``, ``year``, ``indicator``,
        ``subgroup``, ``numerator`` and ``denominator``, one subgroup per group.
    combine:
        Combined-group label mapped to its member subgroups; defaults to `DEFAULT_COMBINE`
        (Native Hawaiian or Other Pacific Islander, Asian, Asian or Pacific Islander). Members
        not in the data are ignored, and a combination with fewer than two members present
        is not added. A member that has no row for a place, year and indicator makes the
        combined count missing there, as a suppressed one does.

    Returns
    -------
    pandas.DataFrame
        `tidy` (a copy) with the combined rows appended. Combined rows have only the columns
        ``geo_id``, ``geo_name``, ``state``, ``year``, ``indicator``, ``subgroup`` (the label),
        ``numerator`` and ``denominator``; other columns are missing for them.

    Examples
    --------
    >>> t = pd.DataFrame({"geo_id": "HI", "geo_name": "Hawaii", "state": "HI", "indicator": "preterm",
    ...                   "year": [2023, 2023, 2024, 2024], "subgroup": ["Samoan", "Hawaiian"] * 2,
    ...                   "numerator": [8.0, 15.0, None, 14.0], "denominator": [90.0, 160.0, 95.0, 150.0]})
    >>> out = add_combined_groups(t, {"NHOPI (combined)": ["Samoan", "Hawaiian"]})
    >>> out[out["subgroup"] == "NHOPI (combined)"][["year", "numerator", "denominator"]]
       year  numerator  denominator
    4  2023       23.0        250.0
    5  2024        NaN        245.0
    """
    combine = combine if combine is not None else DEFAULT_COMBINE
    present = set(tidy["subgroup"].unique())
    keys = ["geo_id", "geo_name", "state", "year", "indicator"]
    new = []
    for label, members in combine.items():
        mem = [m for m in members if m in present]
        if label in present or len(mem) < 2:
            continue
        m = tidy[tidy["subgroup"].isin(mem)]
        g = m.groupby(keys)
        agg = g.agg(numerator=("numerator", "sum"), denominator=("denominator", "sum"),
                    n=("subgroup", "nunique"), num_missing=("numerator", lambda x: x.isna().any()),
                    den_missing=("denominator", lambda x: x.isna().any())).reset_index()
        agg.loc[agg["num_missing"] | (agg["n"] < len(mem)), "numerator"] = np.nan
        agg.loc[agg["den_missing"] | (agg["n"] < len(mem)), "denominator"] = np.nan
        agg["subgroup"] = label
        new.append(agg[keys + ["subgroup", "numerator", "denominator"]])
    return pd.concat([tidy] + new, ignore_index=True) if new else tidy.copy()


def choose_reported(pooled: pd.DataFrame, combine: dict | None = None) -> pd.DataFrame:
    """For each estimate, say what to report: itself if reliable, otherwise the first reliable
    combined group it belongs to (in the order given), otherwise "insufficient data".

    Parameters
    ----------
    pooled:
        The output of `pooled_estimates` (on a table that includes the combined groups, from
        `add_combined_groups`).
    combine:
        The same combinations given to `add_combined_groups`; defaults to `DEFAULT_COMBINE`.
        Their order sets which combined group is tried first. A combined group counts only
        if it is reliable for the same place, indicator and window.

    Returns
    -------
    pandas.DataFrame
        A copy of `pooled` with two columns added: ``combined_from``, the member groups of a
        combined group joined by ``" + "`` (empty for other groups), and ``report_as``, the
        group whose estimate to report (``subgroup`` itself, a combined group's label, or
        ``"insufficient data"``); see docs/data_dictionary.md (``pooled_estimates.csv``).

    Examples
    --------
    >>> p = pd.DataFrame({"geo_id": "HI", "indicator": "preterm", "window": "2022-2024",
    ...                   "subgroup": ["Samoan", "Hawaiian", "Chinese", "NHOPI (combined)"],
    ...                   "status": ["unreliable (<20 events)", "reliable",
    ...                              "suppressed (<10 events)", "reliable"]})
    >>> choose_reported(p, {"NHOPI (combined)": ["Samoan", "Hawaiian"]})[["subgroup", "report_as"]]
               subgroup          report_as
    0            Samoan   NHOPI (combined)
    1          Hawaiian           Hawaiian
    2           Chinese  insufficient data
    3  NHOPI (combined)   NHOPI (combined)
    """
    combine = combine if combine is not None else DEFAULT_COMBINE
    p = pooled.copy()
    p["combined_from"] = p["subgroup"].map({k: " + ".join(v) for k, v in combine.items()}).fillna("")
    member_of: dict[str, list[str]] = {}
    for label, members in combine.items():
        for m in members:
            member_of.setdefault(m, []).append(label)
    keys = ["geo_id", "indicator", "window"]
    status = p.set_index(keys + ["subgroup"])["status"].to_dict()

    def report_as(r):
        if r["status"] == "reliable":
            return r["subgroup"]
        for lab in member_of.get(r["subgroup"], []):
            if status.get((r["geo_id"], r["indicator"], r["window"], lab)) == "reliable":
                return lab
        return "insufficient data"

    p["report_as"] = p.apply(report_as, axis=1)
    return p


def combine_small_groups(pooled: pd.DataFrame, combine: dict | None = None, min_events: int = 20) -> pd.DataFrame:
    """Backward-compatible wrapper: decide what to report for already pooled estimates.

    The same as ``choose_reported(pooled, combine)``. `min_events` is ignored: reliability
    is set when pooling (`pooled_estimates`' `min_events`) and read from ``status``.
    """
    return choose_reported(pooled, combine)


def small_numbers_analysis(tidy: pd.DataFrame, window: int = 3, unavailable_years: list[int] | None = None,
                           fill_window: bool = False, combine: dict | None = None, min_events: int = 20,
                           count_indicators=None):
    """Combine groups year by year, pool years, choose what to report and compare windows.

    This is what ``perinatal-ews pooled`` runs. It calls `add_combined_groups` (with
    `combine`), `pooled_estimates` (with `window`, `unavailable_years`, `fill_window`,
    `min_events` and `count_indicators`; `max_span` and `min_years` at their defaults),
    `choose_reported` and `compare_windows`. Arguments are as described there; `tidy` is a
    tidy table at state (or any) level, for example from `to_state`.

    Returns
    -------
    tuple of pandas.DataFrame
        ``(pooled, comparison)``: the pooled estimates with ``combined_from`` and ``report_as``
        (written as ``pooled_estimates.csv``), and the latest window compared with the
        previous one (``pooled_comparison.csv``, columns `COMPARISON_COLUMNS`).
    """
    t = add_combined_groups(tidy, combine)
    p = pooled_estimates(t, window=window, unavailable_years=unavailable_years, fill_window=fill_window,
                         min_events=min_events, count_indicators=count_indicators)
    p = choose_reported(p, combine)
    return p, compare_windows(p, window=window, count_indicators=count_indicators)


COMPARISON_COLUMNS = ["geo_id", "geo_name", "state", "indicator", "subgroup", "latest_window", "latest_rate",
                      "previous_window", "previous_rate", "rate_ratio", "ci_low", "ci_high", "change",
                      "latest_years_missing"]


def compare_windows(pooled: pd.DataFrame, window: int = 3, count_indicators=None) -> pd.DataFrame:
    """Latest pooled window vs the previous, non-overlapping window (rate ratio, 95% CI).

    For indicators in `count_indicators` (counts per population) the log rate ratio's variance is
    1/a + 1/b, without the binomial -1/n terms. With no previous window to compare (data covering
    fewer than two windows), the result has the columns and no rows, so it is written with a header.

    Parameters
    ----------
    pooled:
        The output of `pooled_estimates` (with or without `choose_reported`'s columns).
    window:
        The window length used when pooling; the previous window is the one ending `window`
        years before the latest window's end, so the two do not overlap.
    count_indicators:
        Indicators that are counts per population (see above).

    Returns
    -------
    pandas.DataFrame
        One row per place, indicator and group that has both windows, with the columns in
        `COMPARISON_COLUMNS`: ``geo_id``, ``geo_name``, ``state``, ``indicator``, ``subgroup``,
        ``latest_window``, ``latest_rate``, ``previous_window``, ``previous_rate``,
        ``rate_ratio``, ``ci_low``, ``ci_high``, ``change`` and ``latest_years_missing``; each
        is defined in docs/data_dictionary.md (``pooled_comparison.csv``). The rate ratio and
        its 95% interval are given only when both windows are reliable; ``change`` is
        ``"higher"`` or ``"lower"`` when the whole interval is above or below 1, ``"no clear
        change"`` otherwise, and ``"not compared (an estimate is not reliable)"`` when either
        window is not reliable.

    Examples
    --------
    >>> t = pd.DataFrame({"geo_id": "AK", "geo_name": "Alaska", "state": "AK", "indicator": "preterm",
    ...                   "subgroup": "All", "year": range(2019, 2025),
    ...                   "numerator": [100.0] * 3 + [150.0] * 3, "denominator": 1000.0})
    >>> c = compare_windows(pooled_estimates(t, window=3), window=3).iloc[0]
    >>> c["latest_window"], c["previous_window"], round(float(c["rate_ratio"]), 2), c["change"]
    ('2022-2024', '2019-2021', 1.5, 'higher')
    """
    count_indicators = set(count_indicators or [])
    rows = []
    for key, g in pooled.groupby(["geo_id", "geo_name", "state", "indicator", "subgroup"]):
        g = g.set_index("window_end")
        last = g.index.max()
        prev = last - window
        if prev not in g.index:
            continue
        a, b = g.loc[last], g.loc[prev]
        ok = a["status"] == "reliable" and b["status"] == "reliable"
        rr = lo = hi = np.nan
        verdict = "not compared (an estimate is not reliable)"
        if ok:
            rr = a["rate"] / b["rate"]
            if key[3] in count_indicators:
                se = np.sqrt(1 / a["numerator"] + 1 / b["numerator"])
            else:
                se = np.sqrt(1 / a["numerator"] - 1 / a["denominator"] + 1 / b["numerator"] - 1 / b["denominator"])
            lo, hi = rr * np.exp(-1.96 * se), rr * np.exp(1.96 * se)
            verdict = "higher" if lo > 1 else "lower" if hi < 1 else "no clear change"
        rows.append(dict(zip(["geo_id", "geo_name", "state", "indicator", "subgroup"], key),
                         latest_window=a["window"], latest_rate=a["rate"], previous_window=b["window"],
                         previous_rate=b["rate"], rate_ratio=rr, ci_low=lo, ci_high=hi, change=verdict,
                         latest_years_missing=",".join(x for x in [a["years_unavailable"], a["years_missing_or_suppressed"]] if x)))
    return pd.DataFrame(rows, columns=COMPARISON_COLUMNS)
