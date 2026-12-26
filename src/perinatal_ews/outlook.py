"""Full-year outlook: where each state is likely to finish the current year.

After each monthly update the tool knows January to month *m* of the current
year. This module projects the rest of the year and estimates, for every state
and indicator, the probability that the full year will be flagged.

Method
1. Seasonal step. For every state, indicator and complete past year, compare
   the rate in the remaining months (m+1 to December) with the rate in
   January to *m* (difference in log-odds, ``d``), and the remaining months'
   births with January-to-*m* births.
2. Projection. For the current year, the remaining-months rate is the
   year-to-date rate shifted by the state's typical ``d`` over the last five
   complete years, shrunk toward the all-state average with an empirical-Bayes
   weight (states with noisy histories borrow more from the average).
   Remaining births follow the state's recent births ratio.
3. Uncertainty. The spread of the projection error is learned from past years
   (a national part shared by all states in a year, and a state part), then
   the remaining months are simulated many times, each with binomial noise.
4. Flag probability. Each simulated full year is passed through the standard
   detection method, so the probability means "chance that the full year
   will be flagged by perinatal-ews", using exactly the same rules as before.

Indicators that are counts per population (``model: count`` in the config,
such as the teen birth rate) can have rates above 1, so for them the log rate
takes the place of the log-odds throughout (seasonal step, projection and
error variances) and the remaining months are simulated with Poisson noise.
Their denominators must be person-time that accrues through the year (for a
population, the population times the share of the year covered), so that the
remaining months have a denominator of their own; ``latest.build_tidy`` scales
downloads' annual populations this way. Rows whose remaining denominator is
not positive are left out, as for shares of births.

``backtest`` repeats this for past years using only what was known at month
*m* of each year, and compares the result with how the full year actually
turned out. Every monthly update stores its outlook, so the forecast can be
scored openly once the year is complete.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .detect import detect, indicator_model
from sklearn.metrics import average_precision_score, roc_auc_score

from .forecast import _metrics
from .schema import TOTAL_SUBGROUP

KEY = ["geo_id", "geo_name", "state", "indicator", "year"]

# Bands of the chance that the full year is flagged, for the backtest's calibration table: a band
# covers chances above its lower edge up to and including its upper edge (the first band includes 0).
CHANCE_BANDS = [0.0, 0.05, 0.2, 0.5, 0.8, 1.0]


def _logit(n, d):
    n = np.asarray(n, float)
    d = np.asarray(d, float)
    return np.log((n + 0.5) / (d - n + 0.5))


def _expit(x):
    return 1 / (1 + np.exp(-x))


def _count_indicators(config: dict) -> set[str]:
    """Indicators scored as counts per population (``model: count``)."""
    return {k for k, spec in config.get("indicators", {}).items() if indicator_model(spec) == "count"}


def _link(n, d, count):
    """Log-odds for shares of births, log rate for counts per population (`count` is a boolean mask)."""
    n = np.asarray(n, float)
    d = np.asarray(d, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(count, np.log((n + 0.5) / d), _logit(n, d))


def _link_var(n, d, count):
    """Sampling variance of `_link`: 1/(n+½) + 1/(d-n+½) for shares, 1/(n+½) for counts."""
    n = np.asarray(n, float)
    d = np.asarray(d, float)
    return np.where(count, 1 / (n + 0.5), 1 / (n + 0.5) + 1 / (d - n + 0.5))


def remaining_table(ytd: pd.DataFrame, full: pd.DataFrame, count_indicators=()) -> pd.DataFrame:
    """January-to-m and remaining-months counts for every state, indicator and complete year.

    Only state totals (``subgroup`` "All") are used. A state-year is kept when all four counts
    are present, the remaining denominator is positive and the remaining numerator is not
    negative (the year-to-date and full-year files can disagree slightly); other rows are left
    out, so a year that is not yet complete (no full-year row) never appears.

    Parameters
    ----------
    ytd:
        Tidy counts for January to *m* of each year (columns ``geo_id``, ``geo_name``,
        ``state``, ``indicator``, ``year``, ``subgroup``, ``numerator``, ``denominator``), as
        `perinatal_ews.latest.build_tidy` returns with ``"ytd"``.
    full:
        Tidy counts for whole years, in the same layout (`build_tidy` with ``"full"``).
    count_indicators:
        Indicators that are counts per population; they use the log rate instead of the
        log-odds.

    Returns
    -------
    pandas.DataFrame
        One row per state, indicator and complete year, with ``geo_id``, ``geo_name``,
        ``state``, ``indicator``, ``year``; the counts ``numerator_ytd``, ``denominator_ytd``,
        ``numerator_full`` and ``denominator_full``; the remaining months' ``num_rem`` and
        ``den_rem`` (full year minus January to *m*); ``lr_ytd`` and ``lr_rem``, the log-odds
        (log rate for counts) of each part, with ½ added to the counts; ``d``, the seasonal
        step ``lr_rem - lr_ytd``; ``births_ratio``, ``den_rem / denominator_ytd``; and
        ``var_d``, the sampling variance of ``d``.

    Examples
    --------
    >>> key = {"geo_id": "AK", "geo_name": "Alaska", "state": "AK", "indicator": "preterm_birth",
    ...        "subgroup": "All", "year": 2024}
    >>> ytd = pd.DataFrame([{**key, "numerator": 50.0, "denominator": 500.0}])
    >>> full = pd.DataFrame([{**key, "numerator": 120.0, "denominator": 1000.0}])
    >>> r = remaining_table(ytd, full).iloc[0]
    >>> float(r["num_rem"]), float(r["den_rem"]), float(r["births_ratio"]), round(float(r["d"]), 3)
    (70.0, 500.0, 1.0, 0.379)
    """
    a = ytd[ytd["subgroup"] == TOTAL_SUBGROUP][KEY + ["numerator", "denominator"]]
    b = full[full["subgroup"] == TOTAL_SUBGROUP][KEY + ["numerator", "denominator"]]
    t = a.merge(b, on=KEY, suffixes=("_ytd", "_full"))
    t["num_rem"] = t["numerator_full"] - t["numerator_ytd"]
    t["den_rem"] = t["denominator_full"] - t["denominator_ytd"]
    ok = t[["numerator_ytd", "denominator_ytd", "num_rem", "den_rem"]].notna().all(axis=1) & (t["den_rem"] > 0) \
        & (t["num_rem"] >= 0)
    t = t[ok].copy()
    count = t["indicator"].isin(list(count_indicators)).to_numpy()
    t["lr_ytd"] = _link(t["numerator_ytd"], t["denominator_ytd"], count)
    t["lr_rem"] = _link(t["num_rem"], t["den_rem"], count)
    t["d"] = t["lr_rem"] - t["lr_ytd"]
    t["births_ratio"] = t["den_rem"] / t["denominator_ytd"]
    t["var_d"] = (_link_var(t["numerator_ytd"], t["denominator_ytd"], count)
                  + _link_var(t["num_rem"], t["den_rem"], count))
    return t


def seasonal_step(rem: pd.DataFrame, year: int, history: int = 5) -> pd.DataFrame:
    """Shrunk typical seasonal step (d) and births ratio per state and indicator, from years before `year`.

    For each indicator, each year's national step (the mean ``d`` over states) is taken out,
    so a state's deviation is its own step net of that year's national one. A state's mean
    deviation is shrunk toward zero with the empirical-Bayes weight ``w = tau2 / (tau2 +
    within / n)``, where ``tau2`` is the between-state variance of the mean deviations less
    the average within-state variance over ``n``; when ``tau2`` is zero, every state gets the
    national step. The projected step is the national mean step plus ``w`` times the state's
    mean deviation.

    Parameters
    ----------
    rem:
        The output of `remaining_table` (only ``geo_id``, ``indicator``, ``year``, ``d`` and
        ``births_ratio`` are read).
    year:
        The year being projected; only years from ``year - history`` to ``year - 1`` are used.
    history:
        Number of earlier years to learn from.

    Returns
    -------
    pandas.DataFrame
        One row per state and indicator with any of those years: ``geo_id``, ``indicator``,
        ``dev_mean`` (mean deviation from the national step), ``n`` (years used), ``within``
        (variance of the state's deviations across years; missing with one year), ``br`` (mean
        births ratio over the state's three latest of those years, whatever the row order of
        `rem`), ``w`` (shrinkage weight, 0 to 1) and ``d_hat`` (projected seasonal step).

    Raises
    ------
    ValueError
        If `rem` has no rows in those years.

    Examples
    --------
    A state whose remaining months are consistently worse than the national pattern keeps
    most of that difference:

    >>> rem = pd.DataFrame({"geo_id": ["AK"] * 3 + ["HI"] * 3, "indicator": "preterm_birth",
    ...                     "year": [2021, 2022, 2023] * 2,
    ...                     "d": [0.25, 0.15, 0.20, 0.0, 0.05, -0.05],
    ...                     "births_ratio": [0.5, 0.5, 0.5, 0.52, 0.5, 0.54]})
    >>> s = seasonal_step(rem, 2024).set_index("geo_id")
    >>> s[["n", "br", "w", "d_hat"]].round(3)
            n    br      w  d_hat
    geo_id
    AK      3  0.50  0.969  0.197
    HI      3  0.52  0.969  0.003
    """
    h = rem[(rem["year"] < year) & (rem["year"] >= year - history)]
    h = h.sort_values("year", kind="stable")          # so the births ratio uses each state's latest years
    rows = []
    for ind, g in h.groupby("indicator"):
        nat = g.groupby("year")["d"].mean()
        g = g.assign(d_dev=g["d"] - g["year"].map(nat))      # state step net of that year's national step
        st = g.groupby("geo_id").agg(dev_mean=("d_dev", "mean"), n=("d_dev", "size"), within=("d_dev", "var"),
                                     br=("births_ratio", lambda s: s.tail(3).mean()))
        within = float(st["within"].dropna().mean()) if st["within"].notna().any() else 0.0
        between_obs = float(st["dev_mean"].var()) if len(st) > 1 else 0.0
        tau2 = max(between_obs - within / max(st["n"].mean(), 1), 0.0)
        st["w"] = tau2 / (tau2 + within / st["n"]) if tau2 > 0 else 0.0
        st["d_hat"] = float(nat.mean()) + st["w"] * st["dev_mean"]
        st["indicator"] = ind
        rows.append(st.reset_index())
    return pd.concat(rows, ignore_index=True)


def _deterministic(rem_or_ytd: pd.DataFrame, step: pd.DataFrame, count_indicators=()) -> pd.DataFrame:
    """Point projection of the remaining months for each state and indicator."""
    t = rem_or_ytd.merge(step[["geo_id", "indicator", "d_hat", "br"]], on=["geo_id", "indicator"], how="inner")
    t["lr_ytd"] = _link(t["numerator_ytd"], t["denominator_ytd"], t["indicator"].isin(list(count_indicators)))
    t["lr_rem_hat"] = t["lr_ytd"] + t["d_hat"]
    t["den_rem_hat"] = np.round(t["denominator_ytd"] * t["br"])
    return t


def error_components(rem: pd.DataFrame, years: list[int], history: int = 5,
                     count_indicators=()) -> pd.DataFrame:
    """Projection errors for past years: national (shared within a year) and state components, by indicator.

    Each year in `years` is projected as `outlook` would have projected it, with the seasonal
    step learned from the `history` years before it, and compared with what the remaining
    months actually were.

    Parameters
    ----------
    rem:
        The output of `remaining_table`.
    years:
        Complete years to project; each needs at least one earlier year in `rem` (see
        `seasonal_step`).
    history, count_indicators:
        As for `seasonal_step` and `remaining_table`.

    Returns
    -------
    pandas.DataFrame
        One row per state, indicator and year: ``geo_id``, ``indicator``, ``year``, ``err``
        (actual minus projected log-odds, or log rate, of the remaining months), ``num_rem``
        and ``den_rem`` (the actual remaining counts) and ``samp_var`` (the sampling variance
        of the actual remaining months' log-odds, which `variance_from_errors` removes).
    """
    out = []
    for y in years:
        step = seasonal_step(rem, y, history)
        cur = rem[rem["year"] == y]
        p = _deterministic(cur, step, count_indicators)
        p["err"] = p["lr_rem"] - p["lr_rem_hat"]
        out.append(p[["geo_id", "indicator", "year", "err", "num_rem", "den_rem"]])
    e = pd.concat(out, ignore_index=True)
    e["samp_var"] = _link_var(e["num_rem"], e["den_rem"], e["indicator"].isin(list(count_indicators)))
    return e


def variance_from_errors(err: pd.DataFrame) -> dict:
    """Per-indicator variance of the national and the state part of the projection error (sampling noise removed).

    The national part of a year's error is the mean error over states in that year; the state
    part is the rest. ``var_national`` is the mean square of the national parts (0 with only
    one year); ``var_state`` is the mean square of the state parts less the mean sampling
    variance, floored at 0.

    Parameters
    ----------
    err:
        The output of `error_components` (``indicator``, ``year``, ``err`` and ``samp_var``
        are read).

    Returns
    -------
    dict
        ``{indicator: {"var_national": float, "var_state": float}}``, as `simulate` reads it.

    Examples
    --------
    >>> err = pd.DataFrame({"geo_id": ["AK", "HI"] * 3, "indicator": "preterm_birth",
    ...                     "year": [2021, 2021, 2022, 2022, 2023, 2023],
    ...                     "err": [0.05, 0.03, -0.02, -0.06, 0.01, 0.03], "samp_var": 0.0001})
    >>> v = variance_from_errors(err)["preterm_birth"]
    >>> round(v["var_national"], 6), round(v["var_state"], 6)
    (0.0012, 0.0001)
    """
    res = {}
    for ind, g in err.groupby("indicator"):
        nat = g.groupby("year")["err"].mean()
        state_part = g["err"] - g["year"].map(nat)
        var_state = max(float((state_part ** 2).mean() - g["samp_var"].mean()), 0.0)
        var_nat = float((nat ** 2).mean()) if len(nat) > 1 else 0.0
        res[ind] = {"var_national": var_nat, "var_state": var_state}
    return res


def simulate(ytd_now: pd.DataFrame, full_past: pd.DataFrame, step: pd.DataFrame, variances: dict, config: dict,
             year: int, n_draws: int = 300, seed: int = 0) -> pd.DataFrame:
    """Simulate the full year `year` and run detection on each draw.

    Each draw adds a national error (one per indicator, shared by all states) and a state error
    to the projected log-odds (log rate for counts) of the remaining months, then draws the
    remaining events: binomial for shares of births, Poisson for counts per population. The
    remaining denominator is the projected one (year-to-date denominator times the state's
    ``br``, rounded). The simulated full year is added to the earlier full years and passed
    through `perinatal_ews.detect.detect` with `config`, exactly as the real year will be.

    Parameters
    ----------
    ytd_now:
        Tidy January-to-*m* counts including `year` (state totals are used; rows with a missing
        count are left out).
    full_past:
        Tidy whole-year counts; years before `year` form detection's baseline.
    step:
        The output of `seasonal_step` for `year`; states and indicators without a step are
        left out.
    variances:
        The output of `variance_from_errors`; an indicator missing from it gets no error
        beyond binomial or Poisson noise.
    config:
        The detection configuration; its ``model: count`` indicators are simulated as counts.
    year:
        The year to simulate.
    n_draws, seed:
        Number of simulated years and the random seed (the same seed gives the same result).

    Returns
    -------
    pandas.DataFrame
        One row per state and indicator: ``geo_id``, ``geo_name``, ``state``, ``indicator``,
        ``year``, ``rate_ytd`` (January to *m*), ``projected_rate`` (median simulated
        full-year rate), ``projected_low80`` and ``projected_high80`` (10th and 90th
        percentiles), ``p_flag`` (share of draws flagged as an alert or watch) and ``p_alert``
        (share flagged as an alert). A draw in which detection does not score the state counts
        as not flagged. These are the columns of ``outlook.csv`` in docs/data_dictionary.md.
    """
    rng = np.random.default_rng(seed)
    counts = _count_indicators(config)
    cur = ytd_now[(ytd_now["year"] == year) & (ytd_now["subgroup"] == TOTAL_SUBGROUP)]
    cur = cur.rename(columns={"numerator": "numerator_ytd", "denominator": "denominator_ytd"})
    p = _deterministic(cur.dropna(subset=["numerator_ytd", "denominator_ytd"]), step, counts).reset_index(drop=True)
    is_count = p["indicator"].isin(list(counts)).to_numpy()
    past = full_past[(full_past["year"] < year) & (full_past["subgroup"] == TOTAL_SUBGROUP)]
    inds = sorted(p["indicator"].unique())
    flag = np.zeros(len(p))
    alert = np.zeros(len(p))
    rates = np.zeros((n_draws, len(p)))
    key = list(zip(p["geo_id"], p["indicator"]))
    for i in range(n_draws):
        nat = {k: rng.normal(0, np.sqrt(variances.get(k, {}).get("var_national", 0.0))) for k in inds}
        sd_state = p["indicator"].map(lambda k: np.sqrt(variances.get(k, {}).get("var_state", 0.0))).to_numpy()
        lr = p["lr_rem_hat"].to_numpy() + p["indicator"].map(nat).to_numpy() + rng.normal(0, 1, len(p)) * sd_state
        den_rem = p["den_rem_hat"].to_numpy()
        if is_count.any():
            rem_num = np.empty(len(p))
            rem_num[~is_count] = rng.binomial(den_rem[~is_count].astype(int), _expit(lr[~is_count]))
            rem_num[is_count] = rng.poisson(den_rem[is_count] * np.exp(lr[is_count]))
        else:                                     # shares of births only: the same draws as before
            rem_num = rng.binomial(den_rem.astype(int), _expit(lr))
        num = p["numerator_ytd"].to_numpy() + rem_num
        den = p["denominator_ytd"].to_numpy() + p["den_rem_hat"].to_numpy()
        rates[i] = num / den
        sim = p[["geo_id", "geo_name", "state", "indicator"]].assign(year=year, subgroup=TOTAL_SUBGROUP,
                                                                     numerator=num, denominator=den)
        d = detect(pd.concat([past, sim], ignore_index=True), config, target_year=year)
        lv = d.set_index(["geo_id", "indicator"])["level"]
        levels = np.array([lv.get(k, "insufficient data") for k in key])
        flag += np.isin(levels, ["alert", "watch"])
        alert += levels == "alert"
    p["rate_ytd"] = p["numerator_ytd"] / p["denominator_ytd"]
    p["projected_rate"] = np.median(rates, axis=0)
    p["projected_low80"] = np.quantile(rates, 0.10, axis=0)
    p["projected_high80"] = np.quantile(rates, 0.90, axis=0)
    p["p_flag"] = flag / n_draws
    p["p_alert"] = alert / n_draws
    p["year"] = year
    cols = ["geo_id", "geo_name", "state", "indicator", "year", "rate_ytd", "projected_rate", "projected_low80",
            "projected_high80", "p_flag", "p_alert"]
    return p[cols]


def _year_is_complete(ytd: pd.DataFrame, full: pd.DataFrame) -> bool:
    """True when the January-to-m window is the whole year (m = December): past years' counts equal their full years."""
    a = ytd[ytd["subgroup"] == TOTAL_SUBGROUP][KEY + ["denominator"]]
    b = full[full["subgroup"] == TOTAL_SUBGROUP][KEY + ["denominator"]]
    t = a.merge(b, on=KEY, suffixes=("_ytd", "_full")).dropna()
    return len(t) > 0 and bool((t["denominator_full"] == t["denominator_ytd"]).all())


def _complete_year(ytd: pd.DataFrame, full_past: pd.DataFrame, config: dict, year: int) -> pd.DataFrame:
    """Outlook for a year whose months are all known: the actual rate and detection result, with no range."""
    cur = ytd[(ytd["year"] == year) & (ytd["subgroup"] == TOTAL_SUBGROUP)].dropna(subset=["numerator", "denominator"])
    past = full_past[(full_past["year"] < year) & (full_past["subgroup"] == TOTAL_SUBGROUP)]
    d = detect(pd.concat([past, cur], ignore_index=True), config, target_year=year)
    lv = d[d["subgroup"] == TOTAL_SUBGROUP].set_index(["geo_id", "indicator"])["level"]
    levels = np.array([lv.get(k, "insufficient data") for k in zip(cur["geo_id"], cur["indicator"])])
    p = cur[["geo_id", "geo_name", "state", "indicator", "year"]].reset_index(drop=True)
    rate = (cur["numerator"] / cur["denominator"]).to_numpy()
    p["rate_ytd"] = p["projected_rate"] = p["projected_low80"] = p["projected_high80"] = rate
    p["p_flag"] = np.isin(levels, ["alert", "watch"]).astype(float)
    p["p_alert"] = (levels == "alert").astype(float)
    return p


def outlook(ytd: pd.DataFrame, full: pd.DataFrame, config: dict, year: int, backtest_years: list[int],
            history: int = 5, n_draws: int = 300, seed: int = 0) -> pd.DataFrame:
    """Full-year outlook for `year`, with error variances learned from `backtest_years`.

    If January to m already covers the whole year, nothing is simulated: the outlook is the actual year
    (projected rate and range equal to the observed rate, flag probability 0 or 1).

    Parameters
    ----------
    ytd:
        Tidy January-to-*m* counts for every year, including `year`.
    full:
        Tidy whole-year counts for complete years (years before `year`).
    config:
        The detection configuration.
    year:
        The year to project.
    backtest_years:
        Complete years whose projection errors set the width of the range (see
        `error_components`); each needs an earlier year in the data.
    history:
        Number of earlier years behind each seasonal step.
    n_draws, seed:
        As for `simulate`.

    Returns
    -------
    pandas.DataFrame
        The columns of `simulate`: ``geo_id``, ``geo_name``, ``state``, ``indicator``,
        ``year``, ``rate_ytd``, ``projected_rate``, ``projected_low80``, ``projected_high80``,
        ``p_flag`` and ``p_alert``.
    """
    if _year_is_complete(ytd, full):
        return _complete_year(ytd, full, config, year)
    counts = _count_indicators(config)
    rem = remaining_table(ytd, full, counts)
    variances = variance_from_errors(error_components(rem, backtest_years, history, counts))
    step = seasonal_step(rem, year, history)
    return simulate(ytd, full, step, variances, config, year, n_draws, seed)


def calibration_by_band(y, p_flag, bands=CHANCE_BANDS) -> list[dict]:
    """How often the full year was actually flagged, by band of the outlook's chance of a flag.

    Parameters
    ----------
    y:
        1 where the full year was flagged (alert or watch), else 0.
    p_flag:
        The outlook's chance of a flag for the same rows.
    bands:
        Band edges from 0 to 1; a band covers chances above its lower edge up to and including its
        upper edge, and the first band also includes 0.

    Returns
    -------
    list of dict
        One entry per band with at least one row, in order: ``from`` and ``to`` (the band's edges),
        ``n`` (rows), ``flags`` (rows whose full year was flagged), ``mean_chance`` (average
        ``p_flag``) and ``observed`` (``flags`` / ``n``).
    """
    y = np.asarray(y, dtype=float)
    p = np.asarray(p_flag, dtype=float)
    out = []
    for i, (lo, hi) in enumerate(zip(bands[:-1], bands[1:])):
        inside = np.isfinite(p) & (p <= hi) & ((p > lo) if i else (p >= lo))
        n = int(inside.sum())
        if n:
            out.append({"from": float(lo), "to": float(hi), "n": n, "flags": int(y[inside].sum()),
                        "mean_chance": round(float(p[inside].mean()), 3),
                        "observed": round(float(y[inside].mean()), 3)})
    return out


def backtest(ytd: pd.DataFrame, full: pd.DataFrame, config: dict, years: list[int], history: int = 5,
             n_draws: int = 200, seed: int = 0, forward_only: bool = False) -> tuple[pd.DataFrame, dict]:
    """Outlook for each past year using only January to m, scored against the actual full year.

    The seasonal step for year t always comes from years before t. The error variances that set the
    width of the simulated range come, by default, from the other backtest years (leave one year out),
    which includes years after t: information that was not available at month m of year t. With
    `forward_only=True` they come only from complete years before t (every year with at least two years
    of history before it), so the backtest uses nothing from the future.

    Baselines: "the full year will be flagged if the year so far is flagged" (a yes/no rule), and the
    year-so-far detection z-score in the harmful direction used as a ranking score.

    Parameters
    ----------
    ytd, full, config, history:
        As for `outlook`; `full` must include the years in `years`.
    years:
        Complete years to project and score. Each draw for year t uses seed ``seed + t``.
    n_draws, seed:
        As for `simulate`.
    forward_only:
        Learn the error variances only from years before t (see above).

    Returns
    -------
    rows : pandas.DataFrame
        One row per state, indicator and year for which detection on the actual full year
        returned a row (an "insufficient data" level counts as not flagged):
        the columns of `simulate`, plus ``actual_level`` and ``actual_rate`` (detection on the
        actual full year), ``ytd_level`` (detection on January to *m*) and ``ytd_z`` (its
        z-score, sign flipped for ``lower_is_worse`` indicators so higher is always worse).
    summary : dict
        ``years``; ``state_indicators`` (rows scored); ``full_year_flags`` (rows whose full
        year was an alert or watch); ``interval80_coverage`` (share of actual rates inside the
        80% range); ``outlook``, the ranking metrics of ``p_flag`` (``n``, ``positives``,
        ``prevalence``, ``auroc``, ``auprc``, ``brier``, ``precision_top10pct`` and
        ``recall_top10pct``; only ``n``, ``positives`` and missing ``auroc``, ``auprc`` and
        ``brier`` when no year or every year was flagged); ``outlook_at_50pct`` and
        ``year_so_far_flag`` (``sensitivity`` and ``precision`` of flagging when ``p_flag``
        is at least 0.5, and of the year-so-far flag); ``brier_year_so_far_flag``;
        ``variances`` (which years the error variances came from); ``calibration`` (how often
        the full year was flagged, by band of ``p_flag``: see `calibration_by_band`); and, when both outcomes
        occur, ``year_so_far_z_score`` (``n``, ``auroc`` and ``auprc`` of ranking by
        ``ytd_z``).

    Raises
    ------
    ValueError
        With `forward_only`, when a year has fewer than two complete years before it to learn
        the error variances from.
    """
    counts = _count_indicators(config)
    rem = remaining_table(ytd, full, counts)
    if forward_only:
        first = int(rem["year"].min()) + 2
        err_years = sorted(y for y in rem["year"].unique() if first <= y < max(years))
        err = error_components(rem, err_years, history, counts)
    else:
        err = error_components(rem, years, history, counts)
    rows = []
    for t in years:
        if forward_only:
            prior = err[err["year"] < t]
            if prior["year"].nunique() < 2:
                raise ValueError(f"forward-only backtest: fewer than two complete years before {t} "
                                 "to learn the error variances")
            variances = variance_from_errors(prior)
        else:
            variances = variance_from_errors(err[err["year"] != t])
        step = seasonal_step(rem, t, history)
        sim = simulate(ytd, full, step, variances, config, t, n_draws, seed + t)
        actual = detect(full[full["year"] <= t], config, target_year=t)
        actual = actual[actual["subgroup"] == TOTAL_SUBGROUP].set_index(["geo_id", "indicator"])
        so_far = detect(ytd[ytd["year"] <= t], config, target_year=t)
        so_far = so_far[so_far["subgroup"] == TOTAL_SUBGROUP].set_index(["geo_id", "indicator"])
        k = list(zip(sim["geo_id"], sim["indicator"]))
        sim["actual_level"] = [actual["level"].get(x) for x in k]
        sim["actual_rate"] = [actual["rate"].get(x) for x in k]
        sim["ytd_level"] = [so_far["level"].get(x) for x in k]
        sign = sim["indicator"].map(lambda i: -1.0 if config["indicators"].get(i, {}).get("direction")
                                    == "lower_is_worse" else 1.0)
        sim["ytd_z"] = [so_far["z"].get(x) for x in k] * sign
        rows.append(sim)
    bt = pd.concat(rows, ignore_index=True).dropna(subset=["actual_level"])
    y = bt["actual_level"].isin(["alert", "watch"]).astype(float)
    ytd_flag = bt["ytd_level"].isin(["alert", "watch"]).astype(float)
    inside = (bt["actual_rate"] >= bt["projected_low80"]) & (bt["actual_rate"] <= bt["projected_high80"])

    def acc(pred):
        tp = float(((pred == 1) & (y == 1)).sum())
        return {"sensitivity": tp / max(float(y.sum()), 1), "precision": tp / max(float(pred.sum()), 1)}

    summary = {
        "years": [int(x) for x in years], "state_indicators": int(len(bt)), "full_year_flags": int(y.sum()),
        "interval80_coverage": round(float(inside.mean()), 3),
        "outlook": {k: (round(float(v), 4) if isinstance(v, (float, np.floating)) and np.isfinite(v) else v)
                    for k, v in _metrics(y, bt["p_flag"]).items()},
        "outlook_at_50pct": {k: round(v, 3) for k, v in acc((bt["p_flag"] >= 0.5).astype(float)).items()},
        "year_so_far_flag": {k: round(v, 3) for k, v in acc(ytd_flag).items()},
        "brier_year_so_far_flag": round(float(((ytd_flag - y) ** 2).mean()), 4),
        "variances": "earlier years only" if forward_only else "other backtest years (leave one year out)",
        "calibration": calibration_by_band(y, bt["p_flag"]),
    }
    z = bt["ytd_z"].to_numpy(dtype=float)
    ok = np.isfinite(z)
    if ok.any() and len(np.unique(y[ok])) == 2:
        summary["year_so_far_z_score"] = {
            "n": int(ok.sum()),
            "auroc": round(float(roc_auc_score(y[ok], z[ok])), 4),
            "auprc": round(float(average_precision_score(y[ok], z[ok])), 4)}
    return bt, summary


def outlook_with_backtest(ytd: pd.DataFrame, full: pd.DataFrame, config: dict, year: int,
                          backtest_years: list[int], months_known: int, n_draws: int = 300,
                          backtest_draws: int = 150) -> tuple[pd.DataFrame, dict | None]:
    """The monthly update's outlook step: the outlook for `year` and its backtest summary.

    When January to m already covers the whole year (data through December), nothing remains to project,
    so the backtest is skipped and the summary is None.

    Parameters
    ----------
    ytd, full, config, year, backtest_years:
        As for `outlook`; the backtest scores `backtest_years`.
    months_known:
        *m*, recorded in the summary.
    n_draws, backtest_draws:
        Simulations for the outlook and for each backtest year.

    Returns
    -------
    outlook : pandas.DataFrame
        As `outlook` returns (written to ``outlook.csv``).
    summary : dict or None
        The `backtest` summary with ``months_known`` added (written to
        ``outlook_backtest.json``), or None when the year is complete.
    """
    ol = outlook(ytd, full, config, year, backtest_years, n_draws=n_draws)
    if _year_is_complete(ytd, full):
        return ol, None
    _, bt = backtest(ytd, full, config, backtest_years, n_draws=backtest_draws)
    bt["months_known"] = months_known
    return ol, bt


def score_archived(archived: pd.DataFrame, actual: pd.DataFrame) -> dict:
    """Score an outlook saved earlier against the completed year's detection results.

    Parameters
    ----------
    archived:
        An outlook as `outlook` returned it (for example a dated ``outlook.csv``).
    actual:
        `perinatal_ews.detect.detect` on the completed year (state totals are used); outlook
        rows with no detection row for their state and indicator are left out.

    Returns
    -------
    dict
        ``state_indicators`` (rows scored), ``full_year_flags`` (alerts or watch flags in the
        completed year), ``interval80_coverage`` (share of actual rates inside the saved 80%
        range) and the ranking metrics of ``p_flag``: ``n``, ``positives``, ``prevalence``,
        ``auroc``, ``auprc``, ``brier``, ``precision_top10pct`` and ``recall_top10pct``
        (only ``n``, ``positives`` and missing ``auroc``, ``auprc`` and ``brier`` when no
        state-indicator or every one was flagged).
    """
    a = actual[actual["subgroup"] == TOTAL_SUBGROUP].set_index(["geo_id", "indicator"])
    k = list(zip(archived["geo_id"], archived["indicator"]))
    lv = pd.Series([a["level"].get(x) for x in k])
    rt = pd.Series([a["rate"].get(x) for x in k])
    ok = lv.notna().to_numpy()
    y = lv[ok].isin(["alert", "watch"]).astype(float).to_numpy()
    arch = archived.reset_index(drop=True)[ok]
    inside = ((rt[ok].to_numpy() >= arch["projected_low80"].to_numpy())
              & (rt[ok].to_numpy() <= arch["projected_high80"].to_numpy()))
    m = _metrics(y, arch["p_flag"].to_numpy())
    return {"state_indicators": int(ok.sum()), "full_year_flags": int(y.sum()),
            "interval80_coverage": round(float(inside.mean()), 3),
            **{k: (round(float(v), 4) if isinstance(v, (float, np.floating)) and np.isfinite(v) else v)
               for k, v in m.items()}}
