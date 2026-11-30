# Data dictionary

What each column in the published results files means, its units, and how missing values appear. Files are comma-separated with a header row. `tests/test_data_dictionary.py` checks that every file documented here exists and that its columns match this page, in order, so a change to a file's columns also has to update this page.

Conventions used throughout:

- **Rates are proportions**, not percentages: 0.0823 means 8.23% of births. Columns ending in `_pct` are percentages.
- `geo_id` is the 5-digit county FIPS code, kept as text so that leading zeros survive (`06059`, not `6059`); read it as a string. `state` is the two-letter postal code.
- An empty cell means the value could not be computed (for example, a suppressed count). It is never a zero.
- `indicator` is the key of an indicator defined in [indicators.md](indicators.md) and the configuration (for example `preterm_birth`). `subgroup` is `All` for the county total, or a group such as `Medicaid` or `Private insurance` (the source of payment for the delivery).

This page covers the main detection files in `results/2024/`, written by `perinatal-ews run`. The other results files (forecast, county context, typology, state results by race, the year-so-far files in `results/latest/` and the map files) are still to be documented; see the [roadmap](ROADMAP.md). The JSON files read by the explorer are described by their schemas (for example [explorer.schema.json](explorer.schema.json)).

## `detections.csv`

Change alerts: one row per indicator, subgroup and county for the target year, comparing the county with its own recent history adjusted for the national trend. The method is in [methodology](methodology.md#detection-for-target-year-t). Rows are sorted by `level` (alert first), then `q_value`, then `z`.

For target year T, the baseline pools years T−4 to T−2 (2020–2022 for 2024); year T−1 is skipped so that a change that began last year is not absorbed into the baseline.

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `subgroup` | text | `All`, or the subgroup scored separately. |
| `geo_id` | text | County FIPS code. |
| `geo_name` | text | County name. |
| `state` | text | State postal code. |
| `year` | year | Target year T. |
| `observed` | births | Births with the outcome in year T (the numerator). Empty when suppressed or not available. |
| `births` | births | Births with a known value for the item in year T (the denominator); births with the item unknown or not stated are left out. |
| `rate` | proportion | `observed` ÷ `births`. |
| `baseline_rate` | proportion | The county's own rate pooled over the baseline years (sum of events ÷ sum of births). |
| `shrunk_baseline_rate` | proportion | The baseline rate after empirical-Bayes shrinkage toward the all-county baseline rate: small counties are pulled toward it, large counties keep their own. |
| `expected` | births | Expected events in year T: `births` × `expected_rate`. |
| `expected_rate` | proportion | `shrunk_baseline_rate` × `peer_drift`: the rate the county would have if it moved with all other counties. |
| `relative_risk` | ratio | `observed` ÷ `expected` (O/E). 1.10 means 10% more events than expected. |
| `excess_cases` | births | `observed` − `expected`; negative when there were fewer events than expected. |
| `z` | standard deviations | (O − E) ÷ √Var, with the variance in the methodology (binomial noise, extra year-to-year variation and error in the baseline). Positive means worse than expected for indicators where higher is worse. |
| `peer_rate` | proportion | All-county rate in year T for the indicator and subgroup (counties with a count that year, pooled). Same on every row of an indicator and subgroup. |
| `peer_drift` | ratio | `peer_rate` ÷ the all-county baseline rate: how much every county moved together. 1.0 when the reference-trend adjustment is turned off. |
| `prior_strength` | births | Strength *k* of the shrinkage prior, in pseudo-births: a county with *k* births in its baseline is pulled halfway to the all-county rate. Same on every row of an indicator and subgroup. |
| `extra_variance_tau2` | unitless | τ², the extra year-to-year variance beyond binomial noise, as a share of the expected count squared. Same on every row of an indicator and subgroup. |
| `z_prev_year` | standard deviations | `z` computed the same way for year T−1 (with its own baseline). |
| `apc` | percent per year | Annual percent change in the odds of the outcome, from a weighted fit of logit(rate) on every year up to T; for count indicators, the change in the rate. Empty with fewer than four usable years. For context only; it does not affect the flag. |
| `p_value` | probability | One-sided p-value for `z` in the direction of harm. |
| `q_value` | probability | Benjamini–Hochberg false-discovery-rate q-value, computed across counties within each indicator and subgroup. |
| `level` | text | `alert` (q ≤ 0.05, O/E ≥ 1.10 and at least 20 events), `watch` (z ≥ 2, O/E ≥ 1.05 and at least 10 events), `stable`, or `insufficient data` (no count in year T, or fewer than two baseline years). |
| `sustained` | True/False | True when z ≥ 2 in the direction of harm in both T and T−1. Reported beside `level`; it does not require the O/E floors. |
| `reliable` | True/False | True when `observed` is at least 20 (NCHS: rates on fewer than 20 events are unreliable). |

## `persistent_burden.csv`

Persistent burden: one row per indicator, subgroup and county, counting the years in the last five in which the county's rate was in the worst fifth of counties. Method: [methodology](methodology.md#persistent-burden).

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `subgroup` | text | `All` in the published file. |
| `geo_id` | text | County FIPS code. |
| `geo_name` | text | County name. |
| `state` | text | State postal code. |
| `window_start` | year | First year of the five-year window. |
| `window_end` | year | Last year of the window (the target year). |
| `years_ranked` | years | Years in the window with a known rate, in which the county was ranked. Missing or suppressed years are skipped, not counted as "not worst". |
| `years_in_worst_quintile` | years | Years in which the county was in the worst fifth (ties at the boundary included). |
| `worst_quintile_years` | text | Those years, comma-separated (for example `2020,2022,2024`); empty when there are none. |
| `reliable` | True/False | False when any worst-quintile year rests on fewer than 20 events. |
| `status` | text | `persistent` (three or more worst-quintile years), `not persistent`, or `insufficient data` (fewer than three ranked years). |

## `data_quality.csv`

Rule-based data checks for the target year against the year before, for county totals (`All`). One row per issue; a county and indicator with no issues has no row.

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `geo_id` | text | County FIPS code. |
| `geo_name` | text | County name. |
| `issue` | text | `missing this year` (a row the year before, none this year), `suppressed or missing count` (a row this year without a numerator), or `denominator jump` (births with a known value changed by more than 30% from the year before). |
| `detail` | text | Plain-language detail, for example `+42% births vs 2023`. |

## `data_anomalies.csv`

Unusual county-year records found by the Isolation Forest data-quality check ([ML and AI methods](ml_methods.md)), across every year in the input and the four core indicators. Only records the model flags are written (about 2% of county-years), most unusual first.

| Column | Units | Meaning |
|---|---|---|
| `geo_id` | text | County FIPS code. |
| `year` | year | Year of the record. |
| `anomaly_score` | score | How easily the model isolated the record (higher is more unusual), between 0 and 1; flagged records score above about 0.5. Compare scores within one run only. |
| `unusual` | True/False | Whether the model flagged the record; always True in the published file, which lists flagged records only. |
| `why_unusual` | text | Up to two features that make the record unusual, each with `(high)` or `(low)`, separated by semicolons; only features at least two robust standard deviations from typical are named, so it can be empty. |
| `geo_name` | text | County name. |
| `state` | text | State postal code. |

## `distribution_drift.csv`

Whether the spread of county rates in the target year has shifted from the baseline years, for each indicator (county totals). A shift affects how far the national-trend adjustment can be trusted.

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `psi` | index | Population stability index between county rates in the baseline years and in the target year, using ten bins set by the baseline's deciles. Empty when there are fewer than ten rates in either period. |
| `status` | text | `stable` (PSI below 0.10), `moderate shift` (0.10 to 0.25), `major shift` (0.25 or more), or `too few areas` when the index could not be computed. |
| `median_rate_baseline` | proportion | Median county rate over the baseline years (county-years pooled). |
| `median_rate_current` | proportion | Median county rate in the target year. |

## `backtest.csv`

Detection rerun as if each earlier year were the current one, for the four core indicators, as a check that the alert rate stays low and steady. One row per year.

| Column | Units | Meaning |
|---|---|---|
| `year` | year | The year treated as the target year. |
| `county_indicators_scored` | count | County-indicator results with a level other than `insufficient data`. |
| `alerts` | count | Results at level `alert`. |
| `watches` | count | Results at level `watch`. |
| `alert_rate_pct` | percent | `alerts` ÷ `county_indicators_scored` × 100. |
| `alerts_persisting_next_year_pct` | percent | Share of that year's alerts whose z was still 1 or more the following year. Empty for the last year, which has no following year in the data. |
