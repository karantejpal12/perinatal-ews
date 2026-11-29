"""Missing-data sensitivity: do alerts depend on how unknown items are handled?

By default, births whose item is "Unknown or Not Stated" are left out of the
indicator's denominator (as in NCHS reports). The other defensible choice is
to count them as births without the outcome. `unknown_sensitivity` runs
detection both ways on the same tidy table and lists, for every area,
indicator and subgroup, the flag under each choice and whether it changed.

The input must have the `unknown` column written by `ingest.wonder_to_tidy`
with its default setting (unknowns left out). Do not pass a table ingested
with `--unknown-in-denominator`: the unknowns would be counted twice.

Under the "included" choice, an area-year whose unknown count is missing
(suppressed) becomes unusable, matching `wonder_to_tidy`, so an area can move
to "insufficient data" for that reason alone; `unknown_missing` marks it.

For an indicator with an `unknown_as_case` rule in its config (gestational
hypertension: the item is unknown but eclampsia is checked), and a tidy table
with the `unknown_as_case` column (`ingest-wonder --unknown-as-case-file`), a
third variant is added: those births are counted as cases, and the remaining
unknowns stay out of the denominator. Its columns end in `_as_case`;
`changed_as_case` compares it with the default. Other indicators get no value.

Counting unknowns as births without the outcome lowers the rate, so it cannot
reveal a rise hidden by cases going unrecorded. The upper-bound variant
counts every birth with the item unknown as a case (columns ending in
`_upper`; `changed_upper` compares it with the default). It is an extreme
bound, not a plausible estimate: where many births are unknown it raises the
rate a lot, so read it as "could the alert depend on unrecorded cases?".

`drift_completeness` covers what the per-area variants cannot: with the
reference-trend adjustment, every area's expected rate moves with the rate of
all areas (`peer_drift`), so a fall in completeness in a few large areas can
create flags in areas whose own data are complete. For each indicator it
recomputes the drift without the areas whose unknown share changed, and
reports how far the drift moves. It does not change detection.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .detect import LEVELS, detect
from .schema import TOTAL_SUBGROUP

KEYS = ["indicator", "subgroup", "geo_id"]


def unknown_in_denominator(tidy: pd.DataFrame) -> pd.DataFrame:
    """Copy of `tidy` with births of unknown status added to each denominator."""
    if "unknown" not in tidy.columns:
        raise ValueError("tidy table has no 'unknown' column; ingest with ingest-wonder (default settings)")
    out = tidy.copy()
    unk = pd.to_numeric(out["unknown"], errors="coerce")
    out["denominator"] = out["denominator"] + unk
    out.loc[out["denominator"].isna(), "numerator"] = np.nan
    return out


def unknown_as_all_cases(tidy: pd.DataFrame) -> pd.DataFrame:
    """Copy of `tidy` with every birth of unknown status counted as a case (upper bound).

    Unknowns are added to both numerator and denominator; a missing
    (suppressed) unknown count makes the row unusable, as in
    `unknown_in_denominator`.
    """
    if "unknown" not in tidy.columns:
        raise ValueError("tidy table has no 'unknown' column; ingest with ingest-wonder (default settings)")
    out = tidy.copy()
    unk = pd.to_numeric(out["unknown"], errors="coerce")
    out["numerator"] = out["numerator"] + unk
    out["denominator"] = out["denominator"] + unk
    return out


def rule_indicators(config: dict) -> list[str]:
    """Indicators whose config has an `unknown_as_case` rule."""
    return [k for k, v in config.get("indicators", {}).items() if (v.get("wonder") or {}).get("unknown_as_case")]


def unknown_as_cases(tidy: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Copy of `tidy` with the `unknown_as_case` births counted as cases (numerator and denominator).

    Only indicators with an `unknown_as_case` rule change; for them a missing
    (suppressed or not downloaded) count makes the row unusable.
    """
    if "unknown_as_case" not in tidy.columns:
        raise ValueError("tidy table has no 'unknown_as_case' column; ingest with --unknown-as-case-file")
    out = tidy.copy()
    rows = out["indicator"].isin(rule_indicators(config))
    add = pd.to_numeric(out.loc[rows, "unknown_as_case"], errors="coerce")
    out.loc[rows, "numerator"] = out.loc[rows, "numerator"] + add
    out.loc[rows, "denominator"] = out.loc[rows, "denominator"] + add
    return out


def unknown_sensitivity(
    tidy: pd.DataFrame,
    config: dict,
    target_year: int | None = None,
    subgroups: list[str] | None = None,
) -> pd.DataFrame:
    """Compare detection with unknowns left out of the denominator and with them included.

    Returns one row per area, indicator and subgroup with the target-year
    unknown share, the rate, z and level under each choice
    (`*_excluded`, `*_included`), `changed` (the level differs) and
    `change` (e.g. "alert -> watch"), and the same under the upper bound
    (`*_upper`, `changed_upper`, `change_upper`). Rows that changed under
    any variant come first.
    """
    target_year = int(target_year or tidy["year"].max())
    base = detect(tidy, config, target_year=target_year, subgroups=subgroups)
    alt = detect(unknown_in_denominator(tidy), config, target_year=target_year, subgroups=subgroups)
    cols = ["rate", "z", "level"]
    if base.empty:
        return pd.DataFrame(columns=KEYS + ["geo_name", "state", "year", "unknown", "unknown_share",
                                            "unknown_missing"] + [f"{c}_{s}" for s in ("excluded", "included")
                                                                  for c in cols] + ["changed", "change"]
                            + [f"{c}_upper" for c in cols] + ["changed_upper", "change_upper"])
    out = base[KEYS + ["geo_name", "state", "year"] + cols].merge(
        alt[KEYS + cols], on=KEYS, how="left", suffixes=("_excluded", "_included"))

    t = tidy[tidy["year"] == target_year].set_index(KEYS)
    unk = pd.to_numeric(t["unknown"], errors="coerce")
    known = t["denominator"]
    idx = pd.MultiIndex.from_frame(out[KEYS])
    out["unknown"] = unk.reindex(idx).to_numpy()
    known = known.reindex(idx).to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        out["unknown_share"] = out["unknown"] / (known + out["unknown"])
    out["unknown_missing"] = np.isnan(out["unknown"].to_numpy(float)) & ~np.isnan(known.astype(float))

    for s in ("excluded", "included"):
        out[f"level_{s}"] = pd.Categorical(out[f"level_{s}"].astype(str), LEVELS, ordered=True)
    out["changed"] = out["level_excluded"] != out["level_included"]
    out["change"] = np.where(out["changed"],
                             out["level_excluded"].astype(str) + " -> " + out["level_included"].astype(str), "")
    order = (KEYS + ["geo_name", "state", "year", "unknown", "unknown_share", "unknown_missing"]
             + [f"{c}_{s}" for s in ("excluded", "included") for c in cols] + ["changed", "change"])

    up = detect(unknown_as_all_cases(tidy), config, target_year=target_year, subgroups=subgroups)
    out = out.merge(up[KEYS + cols].rename(columns={c: f"{c}_upper" for c in cols}), on=KEYS, how="left")
    lvl_up = out["level_upper"].astype(object)
    out["changed_upper"] = lvl_up.astype(str) != out["level_excluded"].astype(str)
    out["change_upper"] = np.where(out["changed_upper"],
                                   out["level_excluded"].astype(str) + " -> " + lvl_up.astype(str), "")
    order += [f"{c}_upper" for c in cols] + ["changed_upper", "change_upper"]
    out["_any"] = out["changed"] | out["changed_upper"]

    rules = rule_indicators(config)
    if "unknown_as_case" in tidy.columns and rules:
        alt2 = detect(unknown_as_cases(tidy, config), config, target_year=target_year, subgroups=subgroups)
        alt2 = alt2[alt2["indicator"].isin(rules)]
        out = out.merge(alt2[KEYS + cols].rename(columns={c: f"{c}_as_case" for c in cols}), on=KEYS, how="left")
        out["unknown_as_case"] = pd.to_numeric(t["unknown_as_case"], errors="coerce").reindex(idx).to_numpy()
        applies = out["indicator"].isin(rules).to_numpy()
        out.loc[~applies, "unknown_as_case"] = np.nan
        lvl = out["level_as_case"].astype(object)
        out["changed_as_case"] = applies & (lvl.astype(str) != out["level_excluded"].astype(str))
        out["change_as_case"] = np.where(out["changed_as_case"], out["level_excluded"].astype(str) + " -> "
                                         + lvl.astype(str), "")
        order += ["unknown_as_case"] + [f"{c}_as_case" for c in cols] + ["changed_as_case", "change_as_case"]
        out["_any"] = out["_any"] | out["changed_as_case"]
    out = out.sort_values(["_any", "changed", "level_excluded", "indicator", "subgroup", "geo_id"],
                          ascending=[False, False, True, True, True, True])
    return out[order].reset_index(drop=True)


def _drift(base: pd.DataFrame, tgt: pd.DataFrame, baseline_years: int, adjust: bool) -> float:
    """Reference-trend drift as in `detect._score_year`: rate of all areas now / in the baseline."""
    base = base.dropna(subset=["numerator", "denominator"])
    counts = base.groupby("geo_id").agg(num=("numerator", "sum"), den=("denominator", "sum"),
                                        n_years=("year", "nunique"))
    counts = counts[counts["n_years"] >= max(2, baseline_years - 1)]
    tgt = tgt.dropna(subset=["numerator", "denominator"])
    ref_base = counts["num"].sum() / counts["den"].sum() if len(counts) else np.nan
    ref_tgt = tgt["numerator"].sum() / tgt["denominator"].sum() if len(tgt) else np.nan
    return float(ref_tgt / ref_base) if (adjust and ref_base > 0 and np.isfinite(ref_tgt)) else 1.0


def drift_completeness(
    tidy: pd.DataFrame,
    config: dict,
    target_year: int | None = None,
    min_share_change: float = 0.02,
    subgroup: str = TOTAL_SUBGROUP,
) -> pd.DataFrame:
    """How much each indicator's reference-trend drift depends on areas whose completeness changed.

    An area's completeness changed when its share of births with the item
    unknown in the target year differs from its share over detection's
    baseline years (same years, same guard) by at least `min_share_change`
    (0.02 = 2 percentage points), in either direction. Areas whose unknown
    count is missing in the target year or every baseline year are not
    counted as changed (`areas_unknown_missing`).

    Returns one row per indicator: `peer_drift` (as in detection),
    `peer_drift_without` (recomputed leaving out the changed areas, in the
    baseline and the target year), `drift_change` (with minus without),
    `areas`, `areas_changed`, `births_share_changed` (their share of
    target-year births), `areas_unknown_missing` and `changed_geo_ids`.
    With `adjust_for_reference_trend: false` both drifts are 1.
    """
    if "unknown" not in tidy.columns:
        raise ValueError("tidy table has no 'unknown' column; ingest with ingest-wonder (default settings)")
    det = config["detection"]
    target_year = int(target_year or tidy["year"].max())
    baseline_years, guard = det["baseline_years"], det.get("guard_years", 1)
    adjust = bool(det["adjust_for_reference_trend"])
    last = target_year - guard
    years = list(range(last - baseline_years, last))
    rows = []
    sub = tidy[tidy["subgroup"] == subgroup].copy()
    sub["unknown"] = pd.to_numeric(sub["unknown"], errors="coerce")
    for indicator, df in sub.groupby("indicator"):
        base = df[df["year"].isin(years)]
        tgt = df[df["year"] == target_year].dropna(subset=["numerator", "denominator"]).set_index("geo_id")
        b = base.dropna(subset=["numerator", "denominator", "unknown"]).groupby("geo_id")[["denominator", "unknown"]].sum()
        share_base = b["unknown"] / (b["denominator"] + b["unknown"])
        share_tgt = tgt["unknown"] / (tgt["denominator"] + tgt["unknown"])
        diff = (share_tgt - share_base.reindex(share_tgt.index)).astype(float)
        changed = sorted(diff.index[diff.abs() >= min_share_change - 1e-12])
        births = tgt["denominator"].sum()
        drift = _drift(base, tgt.reset_index(), baseline_years, adjust)
        without = _drift(base[~base["geo_id"].isin(changed)], tgt.drop(index=changed).reset_index(),
                         baseline_years, adjust)
        rows.append({
            "indicator": indicator, "subgroup": subgroup, "year": target_year,
            "peer_drift": drift, "peer_drift_without": without, "drift_change": drift - without,
            "areas": len(tgt), "areas_changed": len(changed),
            "births_share_changed": float(tgt.loc[changed, "denominator"].sum() / births) if births else np.nan,
            "areas_unknown_missing": int(diff.isna().sum()),
            "changed_geo_ids": ";".join(map(str, changed)),
        })
    cols = ["indicator", "subgroup", "year", "peer_drift", "peer_drift_without", "drift_change", "areas",
            "areas_changed", "births_share_changed", "areas_unknown_missing", "changed_geo_ids"]
    return pd.DataFrame(rows, columns=cols)
