# Data dictionary

What each column in the published results files means, its units, and how missing values appear. Files are comma-separated with a header row. `tests/test_data_dictionary.py` checks that every file documented here exists and that its columns match this page, in order, so a change to a file's columns also has to update this page.

Conventions used throughout:

- **Rates are proportions**, not percentages: 0.0823 means 8.23% of births. Columns ending in `_pct` are percentages.
- `geo_id` is the 5-digit county FIPS code, kept as text so that leading zeros survive (`06059`, not `6059`); read it as a string. `state` is the two-letter postal code.
- An empty cell means the value could not be computed (for example, a suppressed count). It is never a zero.
- `indicator` is the key of an indicator defined in [indicators.md](indicators.md) and the configuration (for example `preterm_birth`). `subgroup` is `All` for the county total, or a group such as `Medicaid` or `Private insurance` (the source of payment for the delivery).

This page covers the files in `results/2024/` written by `perinatal-ews run`: the main detection files, the [forecast files](#forecast-files), the [state and subgroup files](#state-and-subgroup-files) and the [county context files](#county-context-files) (context-adjusted comparison, county types and the need-and-access list), and the [year-so-far files](#year-so-far-files) in `results/latest/` written by the monthly state update. It also covers the [missing-data sensitivity files](#missing-data-sensitivity-files) (`unknown_sensitivity.csv`, `drift_completeness.csv`), which `run` writes only when the input has unknown counts. The [pooled state results](#pooled-state-results) in `results/2024/state_race/` and `state_groups/` (`pooled_estimates.csv`, `pooled_comparison.csv`), written by `perinatal-ews pooled`, and the [CSV files downloaded from the explorer](#explorer-downloads) are at the end. The JSON files read by the explorer are described by their schemas (for example [explorer.schema.json](explorer.schema.json)).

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

## Forecast files

The next-year forecast (`perinatal-ews run --forecast`) predicts, for every county and indicator, the chance that detection will flag the county the following year. The method, features and results are in the [model card](model_card.md). The files below are written to `results/2024/`; all of them except `forecast_scores.csv` describe held-out performance, measured forward in time: for each of the last two years with a known outcome, a model trained only on earlier years predicts that year's outcome.

The outcome ("flagged next year") is the detection z-score of the following year at or above the watch threshold (z ≥ 2) in the harmful direction. It does not apply the O/E and event-count floors of the `watch` and `alert` levels, so it is broader than "at level watch or alert".

Performance columns shared by several files:

- `n`: county-indicator-years with a known outcome; `positives`: those flagged the next year; `prevalence`: `positives` ÷ `n`.
- `auroc`: area under the ROC curve (0.5 is chance). `auprc`: average precision, the area under the precision-recall curve (chance is `prevalence`). `brier`: Brier score, the mean squared difference between predicted risk and the 0/1 outcome (lower is better).
- `precision_top10pct`, `recall_top10pct`: among the 10% of rows with the highest predicted risk, the share flagged the next year, and the share of all flagged rows they contain.

An empty performance cell means it could not be computed, for example when every row in a group had the same outcome.

## `forecast_scores.csv`

The forecast itself: one row per indicator and county in the last year of data (2024), with the features used and the predicted risk of being flagged in the forecast year (2025). Rows are sorted by `risk`, highest first. Feature columns are defined in the [model card](model_card.md#features-known-at-the-end-of-year-t) and [county context](county_context.md).

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `geo_id` | text | County FIPS code. |
| `geo_name` | text | County name. |
| `state` | text | State postal code. |
| `year` | year | The year the features describe (the last year of data). |
| `births` | births | Births with a known value for the item in `year`, as in `detections.csv`. |
| `level_now` | text | Detection level in `year` (`alert`, `watch`, `stable` or `insufficient data`). |
| `z` | standard deviations | Detection z-score in `year`. |
| `z_prev` | standard deviations | Detection z-score in the year before. |
| `relative_risk` | ratio | Observed ÷ expected events in `year`. |
| `logit_rate` | log-odds | The county's rate in `year` on the logit scale, log(rate ÷ (1 − rate)). |
| `logit_change_1y` | log-odds | Change in `logit_rate` since the year before. |
| `logit_change_2y` | log-odds | Change in `logit_rate` over two years. |
| `apc` | percent per year | Annual percent change, as in `detections.csv`. |
| `logit_rate_vs_peer` | log-odds | `logit_rate` minus the logit of the all-county rate in `year`; positive means above other counties. |
| `log_births` | log births | Natural logarithm of `births`. |
| `medicaid_share` | proportion | Medicaid-paid births ÷ all births with the item known, in `year`. Empty without payer rows. |
| `medicaid_private_ratio` | ratio | Rate among Medicaid-paid births ÷ rate among privately insured births. Empty when either is missing or the private rate is zero. |
| `state_change_vs_national` | ratio | The state's rate this year ÷ last year, divided by the same ratio for all counties. Above 1 means the state rose faster than the nation. |
| `state_share_flagged` | proportion | Share of the state's counties at level `watch` or `alert` for the indicator in `year`. |
| `peer_drift` | ratio | As in `detections.csv`: how much every county moved together. |
| `indicator_code` | code | The indicator's position in the configuration (0, 1, …), used by the model as a category; not a quantity. |
| `target` | 0/1 | Whether the county was flagged the following year. Always empty in this file, because the following year is the one being forecast. |
| `z_next` | standard deviations | The following year's z-score in the harmful direction. Always empty here, for the same reason. |
| `ctx_high_blood_pressure` | percent | Adults with high blood pressure (CDC PLACES, model-based and age-adjusted, as are the next five). This and the other `ctx_` columns are present only when the run had county context, and are empty for counties without it. |
| `ctx_obesity` | percent | Adults with obesity. |
| `ctx_diabetes` | percent | Adults with diabetes. |
| `ctx_smoking` | percent | Adults who smoke. |
| `ctx_depression` | percent | Adults with depression. |
| `ctx_uninsured` | percent | Adults aged 18–64 without health insurance. |
| `ctx_poverty` | percent | Residents below 150% of the poverty line (American Community Survey via CDC PLACES, as are the next four). |
| `ctx_unemployment` | percent | Unemployment. |
| `ctx_no_high_school` | percent | Adults without a high-school diploma. |
| `ctx_single_parent` | percent | Single-parent households. |
| `ctx_no_broadband` | percent | Households without broadband. |
| `ctx_overdose_rate` | deaths per 100,000 | Drug overdose death rate for `year`, or the nearest earlier year with data (never a later one). |
| `ctx_overdose_change` | deaths per 100,000 | `ctx_overdose_rate` minus the same rate for the year before. |
| `ctx_moud_per_1k_births` | facilities per 1,000 births | Opioid treatment (MOUD) facilities in the county per 1,000 births. A current snapshot applied to every year. |
| `ctx_preg_moud_per_1k_births` | facilities per 1,000 births | MOUD facilities serving pregnant or postpartum patients and taking Medicaid, per 1,000 births. A current snapshot. |
| `ctx_births_per_ld_hospital` | births | Births per hospital offering labour and delivery care. Empty when the county has none. A current snapshot. |
| `risk` | probability | Predicted probability that the county is flagged in `forecast_year`, from the selected model refitted on every year with a known outcome. |
| `top_factors` | text | Up to three features that raise this county's risk most, each with the rise in percentage points when that feature is set back to its typical (median) value, separated by semicolons, for example `one-year rise in rate (+14 pts)`. Approximate (an occlusion method, not SHAP); only factors adding at least 1 point are listed, so it can be empty. Empty for every row when the logistic regression is selected. |
| `forecast_year` | year | The year being forecast (`year` + 1). |
| `size_class` | text | County size by `births`: `small (<1k births)`, `medium (1k-5k)`, `large (5k+)`, or `unknown`. |
| `risk_vs_average` | ratio | `risk` ÷ the share of all county-indicator-years with a known outcome that were flagged the next year. 2 means twice the typical chance. |

## `forecast_metrics.csv`

Each method's held-out performance, averaged over the held-out years. One row per method: the gradient-boosted model, the same model with county context (only when the run had context), and the two baselines, logistic regression on `z` and `z_prev` and persistence (risk a logistic function of the current z alone).

| Column | Units | Meaning |
|---|---|---|
| `model` | text | Method name. |
| `auroc` | unitless | Mean over held-out years. |
| `auprc` | unitless | Mean over held-out years. |
| `brier` | unitless | Mean over held-out years. |
| `precision_top10pct` | proportion | Mean over held-out years. |
| `recall_top10pct` | proportion | Mean over held-out years. |
| `positives` | rows | Mean number flagged per held-out year, so it can end in .5. |
| `n` | rows | Mean number of rows per held-out year. |
| `outcome_years` | text | The held-out outcome years, comma-separated (for example `2023, 2024`). |
| `selected` | True/False | True for the method used for `forecast_scores.csv`: the trainable method (not persistence) with the highest mean `auprc`. |

## `forecast_folds.csv`

The same comparison for each held-out year separately. One row per outcome year and method.

| Column | Units | Meaning |
|---|---|---|
| `outcome_year` | year | The year whose flags were predicted (features from the year before). |
| `model` | text | Method name, as in `forecast_metrics.csv`. |
| `n` | rows | See the shared columns above. |
| `positives` | rows | See above. |
| `prevalence` | proportion | See above. |
| `auroc` | unitless | See above. |
| `auprc` | unitless | See above. |
| `brier` | unitless | See above. |
| `precision_top10pct` | proportion | See above. |
| `recall_top10pct` | proportion | See above. |
| `auprc_gain_vs_best_baseline_ci95` | text | On the gradient-boosted model's row only: 95% bootstrap interval (500 resamples of the year's rows) for its `auprc` minus the better of the two baselines' `auprc`, for example `-0.037 to +0.055`. An interval that includes 0 means no clear gain. Empty on other rows. |

## `forecast_by_size.csv`

Held-out performance of the selected method by county size, pooling both held-out years. Size is from the births in the year the features describe; rows of unknown size are left out.

| Column | Units | Meaning |
|---|---|---|
| `size_class` | text | `small (<1k births)`, `medium (1k-5k)` or `large (5k+)`. |
| `n` | rows | See the shared columns above. |
| `positives` | rows | See above. |
| `prevalence` | proportion | See above. |
| `auroc` | unitless | See above. |
| `auprc` | unitless | See above. |
| `brier` | unitless | See above. |
| `precision_top10pct` | proportion | Within the size class. |
| `recall_top10pct` | proportion | Within the size class. |

## `forecast_by_characteristic.csv`

Held-out performance of the selected method in thirds of county characteristics, pooling both held-out years. Each characteristic is valued in the year the features describe; thirds are cut on the held-out county-indicator-years with a known value, and rows with an unknown value are left out. The poverty rows appear only when the forecast is run with county context. Rurality and race and ethnicity mix are not among the forecast's inputs and are not broken down. Written from the next update onwards.

| Column | Units | Meaning |
|---|---|---|
| `characteristic` | text | `medicaid_share` (Medicaid share of births, from the payer subgroups) or `ctx_poverty` (residents below 150% of poverty, from county context). |
| `label` | text | Plain-language name of the characteristic. |
| `group` | text | `lowest third`, `middle third` or `highest third`. |
| `low` | as characteristic | Lowest value in the group (a proportion for `medicaid_share`, a percentage for `ctx_poverty`). |
| `high` | as characteristic | Highest value in the group. |
| `n` | rows | See the shared columns above. |
| `positives` | rows | See above. |
| `prevalence` | proportion | See above. |
| `auroc` | unitless | See above; empty if the group has no flags or only flags. |
| `auprc` | unitless | See above. |
| `brier` | unitless | See above. |
| `precision_top10pct` | proportion | Within the group. |
| `recall_top10pct` | proportion | Within the group. |

## `forecast_by_indicator.csv`

Held-out performance of the selected method for each indicator, pooling both held-out years.

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `n` | rows | See the shared columns above. |
| `positives` | rows | See above. |
| `prevalence` | proportion | See above. |
| `auroc` | unitless | See above. |
| `auprc` | unitless | See above. |
| `brier` | unitless | See above. |
| `precision_top10pct` | proportion | Within the indicator. |
| `recall_top10pct` | proportion | Within the indicator. |

## `forecast_calibration.csv`

Whether predicted risks match what happened: held-out predictions of the selected method, pooled over both held-out years and split into five equal-sized groups by predicted risk (fewer when many predictions tie). One row per group, lowest risk first. In a well-calibrated model `mean_predicted` and `observed_rate` are close.

| Column | Units | Meaning |
|---|---|---|
| `n` | rows | Rows in the group. |
| `mean_predicted` | probability | Mean predicted risk in the group. |
| `observed_rate` | proportion | Share of the group flagged the next year. |

## `forecast_importance.csv`

How much each feature contributes: permutation importance on the held-out years, the fall in average precision when the feature's values are shuffled (mean of 10 shuffles, then of the held-out years). Higher means more important; values near zero or below mean the feature adds little. One row per feature, most important first.

| Column | Units | Meaning |
|---|---|---|
| `feature` | text | Feature name, as in `forecast_scores.csv`. |
| `importance` | AUPRC points | Importance in the selected gradient-boosted model. When the model with county context is selected, this is that model's importance and the next column is absent. Empty for context features when they are not in the selected model. |
| `importance_context_model` | AUPRC points | Importance in the model with county context, when the run had context but that model was not selected. |
| `label` | text | Plain-language name of the feature, as used in `top_factors`. |

## `forecast_feature_drift.csv`

Whether the features in the year being scored look like those the model was trained on. A large shift means the forecast for the coming year is less certain. One row per feature with at least 20 distinct values (of the context features, only the overdose rate and its change, which vary by year), largest shift first.

| Column | Units | Meaning |
|---|---|---|
| `feature` | text | Feature name. |
| `psi` | index | Population stability index between the training rows (every year with a known outcome) and the rows scored, using ten bins set by the training deciles. Empty when either has fewer than ten values. |
| `status` | text | `stable` (PSI below 0.10), `moderate shift` (0.10 to 0.25), `major shift` (0.25 or more), or `too few values` when the index could not be computed. |

## State and subgroup files

Two more files in `results/2024/` are written by every `perinatal-ews run`: `state_patterns.csv` from the change alerts, and `subgroup_gaps.csv` when the input has subgroups. When nothing qualifies, each is written with its header row and no data rows.

## `state_patterns.csv`

States where many counties are flagged for the same indicator at once, which points to a state-wide change (in coverage, policy or practice, or in how the state records the birth-certificate item) rather than local ones; see [interpreting flags](interpreting_flags.md). One row per indicator and state with at least 3 scored counties of which at least 40% are flagged (`watch` or `alert`, county totals only). Rows are sorted by `share_flagged`, then `flagged`, highest first.

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `state` | text | State postal code. |
| `counties` | count | The state's counties scored for the indicator (level other than `insufficient data`). |
| `flagged` | count | Of those, counties at level `watch` or `alert`. |
| `alerts` | count | Of those, counties at level `alert`. |
| `share_flagged` | proportion | `flagged` ÷ `counties`. |
| `state_rate_baseline` | proportion | Rate pooled over the state's identified counties in the detection baseline years (2020–2022 for 2024). Counties too small to be identified in the data are not included. |
| `state_rate_current` | proportion | The same, in the target year. |
| `national_rate_baseline` | proportion | Rate pooled over all identified counties in the baseline years. |
| `national_rate_current` | proportion | The same, in the target year. |
| `state_change_vs_national` | ratio | (`state_rate_current` ÷ `state_rate_baseline`) ÷ (`national_rate_current` ÷ `national_rate_baseline`): how much more the state's counties moved than all counties. 1.20 means a 20% larger relative change. |
| `year` | year | Target year. |

## `subgroup_gaps.csv`

Within-county gaps between subgroups (the source of payment for the delivery) in the target year: for each county and indicator, the subgroups with the highest and lowest rate, among subgroups whose rate rests on at least 20 events and is not suppressed. Counties with fewer than two such subgroups are left out. A gap describes the county's births, not a change; it is not an alert. Rows are sorted by indicator, then `rate_ratio`, highest first.

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `geo_id` | text | County FIPS code. |
| `geo_name` | text | County name. |
| `state` | text | State postal code. |
| `highest_subgroup` | text | Subgroup with the highest rate. |
| `lowest_subgroup` | text | Subgroup with the lowest rate. |
| `highest_rate` | proportion | Rate in `highest_subgroup`. |
| `lowest_rate` | proportion | Rate in `lowest_subgroup`. |
| `rate_ratio` | ratio | `highest_rate` ÷ `lowest_rate`. |
| `rate_difference` | proportion | `highest_rate` − `lowest_rate` (0.02 is 2 percentage points). |
| `peer_rate_ratio` | ratio | The same ratio for all counties in the file pooled by subgroup (highest subgroup rate ÷ lowest), so a county's gap can be read against the usual gap. Same on every row of an indicator. |
| `year` | year | Target year. |

## County context files

Written by `perinatal-ews run --context data/context/county_context.csv`, which adds county health, social, overdose and access measures ([county context](county_context.md)). The context-adjusted comparison and the need-and-access list are described there; the county types in [machine learning methods](ml_methods.md#county-types-clustering). Context column names (`bphigh`, `acs_pov150`, `overdose_rate_2024` and so on) are those of `county_context.csv`, listed in [county context](county_context.md#data).

## `context_benchmark.csv`

Compared with similar counties: one row per indicator and county, comparing the county's pooled rate over the last three years (2022–2024) with the rate a model predicts from its context alone. Only counties with a count in all three years and at least 20 events are included, and only indicators with at least 50 such counties. Predictions are out-of-fold (5-fold cross-validation), so no county is compared with a model that saw it.

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `geo_id` | text | County FIPS code. |
| `geo_name` | text | County name. |
| `state` | text | State postal code. |
| `numerator` | births | Births with the outcome, summed over the pooled years. |
| `denominator` | births | Births with a known value for the item, summed over the pooled years. |
| `n_years` | years | Years pooled (always 3). |
| `observed_rate` | proportion | `numerator` ÷ `denominator`. |
| `context_expected_rate` | proportion | Rate predicted from the county's context by the gradient-boosted model. |
| `similar_range_low` | proportion | Lower end of the 90% range for counties like this one (cross-conformal prediction): a county that behaved like similar counties would fall inside the range 90% of the time. |
| `similar_range_high` | proportion | Upper end of that range. |
| `ratio_to_similar` | ratio | `observed_rate` ÷ `context_expected_rate`. |
| `z_vs_similar` | standard deviations | (Observed − expected events) ÷ the standard deviation from binomial noise plus the spread the model does not explain. |
| `compared_with_similar` | text | `higher than similar counties` (rate above the range), `lower than similar counties` (below it) or `in line with similar counties`. |

## `context_benchmark_quality.csv`

How well context predicts each indicator's county rates, and whether the ranges have the coverage they claim. One row per indicator in `context_benchmark.csv`.

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `counties` | count | Counties compared. |
| `years_pooled` | text | First and last year pooled, as `2022-2024`. |
| `r2_context_model` | proportion | Cross-validated R² of the context model (log-odds, weighted by births). Can be below 0 when the model predicts worse than the overall mean. |
| `r2_state_average` | proportion | The same for a baseline that predicts each county by the births-weighted average of its state's other counties. |
| `interval_target_coverage` | proportion | Coverage the ranges aim for (0.9). |
| `interval_empirical_coverage` | proportion | Share of counties whose rate falls inside their range. |

## `county_typology.csv`

County types (k-means clustering on recent outcome levels, size and context): one row per county.

| Column | Units | Meaning |
|---|---|---|
| `geo_id` | text | County FIPS code. |
| `type` | number | Type number, 1 for the largest type. |
| `type_description` | text | The type's description, from the features on which its average differs most from all counties (see `typology_summary.csv`). |
| `typicality` | proportion | 1 − the percentile rank of the county's distance to its type's centre among all counties: near 1 for a county close to its type's centre, near 0 for one far from it. |

## `typology_summary.csv`

One row per county type.

| Column | Units | Meaning |
|---|---|---|
| `type` | number | Type number. |
| `counties` | count | Counties of this type. |
| `description` | text | Up to three features on which the type is higher than all counties (mean of at least 0.4 standard deviations) and up to two on which it is lower, or `Close to average on most measures`. |

## `typology_profiles.csv`

Each type's average on every clustering feature. One row per type and feature.

| Column | Units | Meaning |
|---|---|---|
| `type` | number | Type number. |
| `feature` | text | Feature name: `level_<indicator>` (the indicator's 2022–2024 rate, log-odds), `log_births` (log of mean yearly births), a context column, or `treatment_access` (log of 1 + MOUD facilities for pregnant patients that accept Medicaid per 1,000 births). The overdose rate is log-transformed. |
| `label` | text | Plain-language name of the feature. |
| `mean_z` | standard deviations | The type's mean of the feature after standardising (centred on the all-county median, divided by the standard deviation, clipped at ±4). |

## `typology_quality.json`

How the number of types was chosen and how stable the types are. A JSON object with these keys:

| Key | Units | Meaning |
|---|---|---|
| `k` | count | Number of types, the k with the best mean silhouette among 4 to 8. |
| `silhouette` | index | Mean silhouette score at `k`, from −1 to 1; higher means better-separated types. |
| `bootstrap_ari_median` | index | Median adjusted Rand index between the full-data types and types fitted on 50 bootstrap resamples; above about 0.6 indicates reasonably stable types. |
| `bootstrap_ari_p10` | index | 10th percentile of the same. |
| `features` | list | The features used, as in `typology_profiles.csv`. Features missing for more than 20% of counties are left out. |
| `k_search` | list | `{"k", "silhouette"}` for each k tried. |

## `need_access.csv`

Need and access review list: counties with a perinatal signal and at least one context concern (high overdose burden, thin perinatal treatment access, thin delivery capacity). One row per listed county, `high` priority first, then by `overdose_rate`, highest first. It is a list for programme planning, not a ranking of need. The cut-offs are quartiles (tenths for delivery capacity) of the scored counties, so they change with the data; the values used are in `thresholds`.

| Column | Units | Meaning |
|---|---|---|
| `geo_id` | text | County FIPS code. |
| `geo_name` | text | County name. |
| `state` | text | State postal code. |
| `births` | births | The county's births in the target year (the largest denominator among the four core indicators). |
| `priority` | text | `high` when the county has a signal, a high overdose burden and thin treatment access; otherwise `review`. |
| `perinatal_signals` | text | The county's alert and watch flags, as `indicator (level)` or `indicator (level, subgroup)`, separated by `; `. Empty when the county is listed for its forecast risk only. |
| `forecast_signals` | text | Indicators with a next-year forecast risk of 30% or more, as `indicator next-year risk NN%`. Empty when none (or when the run had no forecast). |
| `context_reasons` | text | The context concerns that apply, in words. |
| `overdose_rate` | per 100,000 residents | Drug overdose death rate in the latest year available in the context file. Empty when suppressed (1–9 deaths). |
| `preg_moud_medicaid_facilities` | count | Facilities offering medication for opioid use disorder that accept Medicaid and have a programme for pregnant or postpartum patients. |
| `preg_moud_per_1k_births` | per 1,000 births | `preg_moud_medicaid_facilities` ÷ (`births` ÷ 1,000). |
| `ld_hospitals` | count | Hospitals in the county reporting labour and delivery care to CMS. |
| `births_per_ld_hospital` | births | `births` ÷ `ld_hospitals`. Empty when the county has no such hospital. |
| `high_overdose_burden` | true/false | `overdose_rate` in the top quarter of scored counties. |
| `thin_treatment_access` | true/false | No such facility, or `preg_moud_per_1k_births` in the bottom quarter. |
| `thin_delivery_capacity` | true/false | No labour and delivery hospital in the county, or `births_per_ld_hospital` in the top tenth. |
| `thresholds` | text | The three cut-offs used in this run. Same on every row. |

## Year-so-far files

Written to `results/latest/` by the monthly update (`scripts/update_latest.py`, see [UPDATING.md](UPDATING.md)) from CDC's provisional natality data, which are available by state only; a dated copy goes to `results/history/<YYYY-MM>/`. The method is in `perinatal_ews.latest` and `perinatal_ews.outlook`. In these files `geo_id` and `state` are both the state postal code and `geo_name` is the state name; there are no county rows. January to *m* is the window the update used (*m* is `ytd_through_month` in `latest_meta.json`; the latest month is left out when it looks incomplete). For an indicator that is a count per population (`model: count`), year-so-far denominators are person-time (the annual population × *m* ÷ 12), so its rates are per year; the four published indicators are shares of births.

## `state_detections_ytd.csv`

Change alerts for the current year so far, by state: January to *m* of the current year compared with January to *m* of the state's own baseline years, so seasonal patterns cancel out. The columns, the method and the sort order are those of `detections.csv` above, with these differences:

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `subgroup` | text | `All` (state totals only). |
| `geo_id` | text | State postal code. |
| `geo_name` | text | State name. |
| `state` | text | State postal code. |
| `year` | year | The current year, T. |
| `observed` | births | Births with the outcome, January to *m* of year T (provisional). |
| `births` | births | Births with a known value for the item, January to *m* of year T. |
| `rate` | proportion | `observed` ÷ `births`. |
| `baseline_rate` | proportion | The state's rate over January to *m* of years T−4 to T−2 pooled. Years up to 2022 come from final data, later years from the provisional database. |
| `shrunk_baseline_rate` | proportion | `baseline_rate` after empirical-Bayes shrinkage toward the all-state baseline rate. |
| `expected` | births | `births` × `expected_rate`. |
| `expected_rate` | proportion | `shrunk_baseline_rate` × `peer_drift`. |
| `relative_risk` | ratio | `observed` ÷ `expected` (O/E). |
| `excess_cases` | births | `observed` − `expected`. |
| `z` | standard deviations | As in `detections.csv`. |
| `peer_rate` | proportion | All-state rate, January to *m* of year T. |
| `peer_drift` | ratio | `peer_rate` ÷ the all-state baseline rate. |
| `prior_strength` | births | Strength of the shrinkage prior across states, in pseudo-births. |
| `extra_variance_tau2` | unitless | τ² across states, as in `detections.csv`. |
| `z_prev_year` | standard deviations | `z` for January to *m* of year T−1. |
| `apc` | percent per year | Annual percent change, from the January-to-*m* rates of every year up to T. For context only. |
| `p_value` | probability | One-sided p-value for `z` in the direction of harm. |
| `q_value` | probability | Benjamini–Hochberg q-value across states within each indicator. |
| `level` | text | `alert`, `watch`, `stable` or `insufficient data`, with the thresholds of `detections.csv`. |
| `sustained` | True/False | True when z ≥ 2 in the direction of harm for January to *m* of both T and T−1. |
| `reliable` | True/False | True when `observed` is at least 20. |

## `state_detections_YYYY_provisional.csv`

The latest full year that has only provisional data (for example `state_detections_2025_provisional.csv`), scored as a whole year by state: January to December of year T against the whole of years T−4 to T−2. The columns are those of `state_detections_ytd.csv`, with full-year counts in place of January to *m*; `z_prev_year` and `apc` use full years too. The file is replaced, with the year in its name changed, once the next year becomes the latest full provisional year; it is not written when no such year exists.

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `subgroup` | text | `All`. |
| `geo_id` | text | State postal code. |
| `geo_name` | text | State name. |
| `state` | text | State postal code. |
| `year` | year | The full provisional year, T. |
| `observed` | births | Births with the outcome in year T. |
| `births` | births | Births with a known value for the item in year T. |
| `rate` | proportion | `observed` ÷ `births`. |
| `baseline_rate` | proportion | The state's rate over years T−4 to T−2 pooled. |
| `shrunk_baseline_rate` | proportion | `baseline_rate` after shrinkage toward the all-state baseline rate. |
| `expected` | births | `births` × `expected_rate`. |
| `expected_rate` | proportion | `shrunk_baseline_rate` × `peer_drift`. |
| `relative_risk` | ratio | O/E. |
| `excess_cases` | births | `observed` − `expected`. |
| `z` | standard deviations | As in `detections.csv`. |
| `peer_rate` | proportion | All-state rate in year T. |
| `peer_drift` | ratio | `peer_rate` ÷ the all-state baseline rate. |
| `prior_strength` | births | Strength of the shrinkage prior across states. |
| `extra_variance_tau2` | unitless | τ² across states. |
| `z_prev_year` | standard deviations | `z` for year T−1. |
| `apc` | percent per year | Annual percent change over every year up to T. |
| `p_value` | probability | One-sided p-value. |
| `q_value` | probability | q-value across states within each indicator. |
| `level` | text | `alert`, `watch`, `stable` or `insufficient data`. |
| `sustained` | True/False | z ≥ 2 in the direction of harm in both T and T−1. |
| `reliable` | True/False | `observed` is at least 20. |

## `state_race_ytd.csv`

The current year so far by mother's race, for each state and indicator: January to *m* of the current year compared with the same months of the three previous years combined. Groups are CDC WONDER's single-race groups and the combined groups (for example `Asian (combined)`), which are summed year by year from their members and are missing for a year in which any member is suppressed; small groups are reported through a combined group, as in [small numbers](small_numbers.md). One row per state, indicator and group (the state total is in `state_detections_ytd.csv`). This is a comparison with recent years, not a change alert; it has no expected rate or false-discovery control.

| Column | Units | Meaning |
|---|---|---|
| `geo_id` | text | State postal code. |
| `geo_name` | text | State name. |
| `state` | text | State postal code. |
| `year` | year | The current year. |
| `indicator` | text | Indicator key. |
| `subgroup` | text | Mother's race group. |
| `numerator` | births | Births with the outcome, January to *m* of the current year. Empty when suppressed (CDC WONDER suppresses counts of 1–9) or missing. |
| `denominator` | births | Births with a known value for the item, January to *m*. |
| `ref_num` | births | Births with the outcome in the same months of the three previous years, summed. Empty unless all three years have a count. |
| `ref_den` | births | The matching births, summed; empty as for `ref_num`. |
| `ref_years` | count | Previous years with a row for the group (3 when complete). Empty when there is none. |
| `rate` | proportion | `numerator` ÷ `denominator`. |
| `ci_low` | proportion | Lower end of the 95% Wilson interval for `rate` (exact Poisson interval for counts per population). |
| `ci_high` | proportion | Upper end of the same. |
| `ref_rate` | proportion | `ref_num` ÷ `ref_den`. |
| `status` | text | `reliable` (at least 20 events), `unreliable (<20 events)`, or `suppressed or missing`. |
| `rate_ratio` | ratio | `rate` ÷ `ref_rate`. Empty unless `status` is `reliable` and `ref_num` is at least 20. |
| `rr_low` | ratio | Lower end of the 95% interval for `rate_ratio` (log scale, binomial variance; Poisson for counts per population). |
| `rr_high` | ratio | Upper end of the same. |
| `change` | text | `higher` (the interval is above 1), `lower` (below 1), `no clear change`, or `not compared` when `rate_ratio` is empty. |
| `window` | text | The current year, as text. |
| `combined_from` | text | For a combined group, its member groups joined by ` + `; empty for a single group. |
| `report_as` | text | What to report for this row: the group itself when `reliable`, otherwise the first reliable combined group it belongs to, otherwise `insufficient data`. |

## `outlook.csv`

Full-year outlook: where each state is likely to finish the current year, from January to *m* and the state's usual pattern over the rest of the year, simulated and passed through the standard detection method. One row per state and indicator (state totals). How well it has done is in `outlook_backtest.json` and [validation](validation.md#full-year-outlook); that file's `calibration` list gives, for each band of `p_flag` (above `from`, up to and including `to`; the first band includes 0), the backtest's state-indicator-years (`n`), how many were flagged in the full year (`flags`), their average chance (`mean_chance`) and the share flagged (`observed`). When January to *m* is the whole year, nothing is projected: the projected rate and its range equal the actual rate, and `p_flag` and `p_alert` are 0 or 1.

| Column | Units | Meaning |
|---|---|---|
| `geo_id` | text | State postal code. |
| `geo_name` | text | State name. |
| `state` | text | State postal code. |
| `indicator` | text | Indicator key. |
| `year` | year | The current year. |
| `rate_ytd` | proportion | Rate for January to *m*. |
| `projected_rate` | proportion | Median of the simulated full-year rates. |
| `projected_low80` | proportion | 10th percentile of the simulated full-year rates (lower end of the 80% range). |
| `projected_high80` | proportion | 90th percentile (upper end of the 80% range). |
| `p_flag` | probability | Share of simulations in which the full year is flagged (`watch` or `alert`) by the same detection rules as `state_detections_YYYY_provisional.csv`. |
| `p_alert` | probability | Share of simulations in which the full year is at level `alert`. |

## Missing-data sensitivity files

Written to the output folder by `perinatal-ews run` only when the tidy input has the `unknown` column (births with the item "Unknown or Not Stated", kept by `ingest-wonder` with its default settings); the method is in `perinatal_ews.missing` and the [methodology](methodology.md). The published results do not have them yet, because the published data do not include unknown counts (see the [roadmap](ROADMAP.md)); `tests/test_data_dictionary.py` checks this section against what the code writes on synthetic data with unknown counts instead. With `run --level state`, `geo_id` and `state` are both the state postal code and unknown counts are summed from the counties (a state-year's count is missing if any of its counties' is).

## `unknown_sensitivity.csv`

Does a flag depend on how births with the item unknown are handled? Detection is run on the same data three ways: unknowns left out of the denominator (the default, `*_excluded`), counted as births without the outcome (`*_included`), and all counted as cases (`*_upper`, an extreme upper bound, not an estimate). One row per area, indicator and subgroup scored in the target year. Rows whose level changes under any variant come first, those that change between `excluded` and `included` before the others, then by default level (`alert` first), indicator, subgroup and `geo_id`. The last four columns are written only when the input also has the `unknown_as_case` column (`ingest-wonder --unknown-as-case-file`), for indicators with an `unknown_as_case` rule in the config (gestational hypertension: the item is unknown but eclampsia is checked); they are empty for other indicators.

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `subgroup` | text | `All`, or the subgroup scored separately. |
| `geo_id` | text | County FIPS code (state postal code at state level). |
| `geo_name` | text | Area name. |
| `state` | text | State postal code. |
| `year` | year | Target year T. |
| `unknown` | births | Births with the item unknown or not stated in year T. Empty when the count is suppressed. |
| `unknown_share` | proportion | `unknown` ÷ (births with a known value + `unknown`). |
| `unknown_missing` | True/False | True when the area has births in year T but its unknown count is missing (suppressed), so it is `insufficient data` under `included` and `upper` for that reason alone. |
| `rate_excluded` | proportion | Rate with unknowns left out of the denominator, as in `detections.csv`. |
| `z_excluded` | standard deviations | `z` as in `detections.csv`. |
| `level_excluded` | text | Level as in `detections.csv`. |
| `rate_included` | proportion | Rate with unknowns counted as births without the outcome (in every year, including the baseline). |
| `z_included` | standard deviations | `z` under that choice. |
| `level_included` | text | Level under that choice. |
| `changed` | True/False | True when `level_included` differs from `level_excluded`. |
| `change` | text | The change as `<excluded> -> <included>`, for example `alert -> watch`; empty when unchanged. |
| `rate_upper` | proportion | Rate with every unknown counted as a case (numerator and denominator). |
| `z_upper` | standard deviations | `z` under the upper bound. |
| `level_upper` | text | Level under the upper bound. |
| `changed_upper` | True/False | True when `level_upper` differs from `level_excluded`. |
| `change_upper` | text | `<excluded> -> <upper>`; empty when unchanged. |
| `unknown_as_case` | births | Births in year T with the item unknown that the indicator's `unknown_as_case` rule counts as cases (for gestational hypertension, eclampsia checked). Empty for other indicators or when suppressed. |
| `rate_as_case` | proportion | Rate with those births counted as cases and the other unknowns still left out. |
| `z_as_case` | standard deviations | `z` under that variant. |
| `level_as_case` | text | Level under that variant. |
| `changed_as_case` | True/False | True when `level_as_case` differs from `level_excluded`; always False for indicators without the rule. |
| `change_as_case` | text | `<excluded> -> <as_case>`; empty when unchanged. |

## `drift_completeness.csv`

How much each indicator's reference-trend drift depends on areas whose completeness changed. Every area's expected rate moves with the rate of all areas (`peer_drift` in `detections.csv`), so a fall in completeness in a few large areas can move flags in areas whose own data are complete. An area's completeness changed when its share of births with the item unknown in the target year differs by 2 percentage points or more, in either direction, from its share over detection's baseline years. One row per indicator, for the `All` subgroup. A diagnostic only: detection is unchanged.

| Column | Units | Meaning |
|---|---|---|
| `indicator` | text | Indicator key. |
| `subgroup` | text | `All`. |
| `year` | year | Target year T. |
| `peer_drift` | ratio | The drift as used by detection: all-area rate in year T ÷ all-area baseline rate. 1.0 when the reference-trend adjustment is turned off. |
| `peer_drift_without` | ratio | The drift recomputed leaving out the areas whose completeness changed, in both the baseline and year T. |
| `drift_change` | ratio | `peer_drift` − `peer_drift_without`. `run` reports the indicators where it is 0.01 or more either way. |
| `areas` | count | Areas with a usable count in year T. |
| `areas_changed` | count | Areas whose completeness changed, as defined above. |
| `births_share_changed` | proportion | Their share of year-T births with a known value. |
| `areas_unknown_missing` | count | Areas whose unknown count is missing in year T or in every baseline year, so whether their completeness changed is not known; they are not counted as changed and stay in both drifts. |
| `changed_geo_ids` | text | `geo_id` of each area whose completeness changed, separated by semicolons; empty when there are none. |

## Pooled state results

Written by `perinatal-ews pooled` (`perinatal_ews.pooling.small_numbers_analysis`; method in [small numbers](small_numbers.md)), which pools a window of years for every state, group and indicator, combines small race groups, and compares the latest window with the one before it. The published results are in two folders, each with both files: `results/2024/state_race/` (the four indicators by mother's race) and `results/2024/state_groups/` (the added measures by mother's race, and every indicator by Hispanic origin and by payer). Both were run on state-level CDC WONDER exports with `--window 3` and no `--unavailable-years`, so the windows are 2016–2018 to 2022–2024 and the latest is compared with 2019–2021. `scripts/build_explorer_data.py --state-race` reads them (the first folder wins where both have a row) to build the explorer's `state_race.json`.

In both files `geo_id` and `state` are the state postal code and `geo_name` is the state name. `subgroup` is a mother's race group as in the CDC WONDER export (for example `Black`, `Chinese`), `All`, a combined group ending in "(combined)" that the tool adds year by year, or, in `state_groups/`, a group prefixed `Hispanic origin: ` or `Payer: ` (for example `Payer: Medicaid`). Indicators with `model: count` (counts per population, when `--config` lists any) have a population in place of births and exact Poisson intervals; the published indicators are all shares of births.

## `pooled_estimates.csv`

One row per state, indicator, group and window, sorted by state, indicator, group and window. Use a rate only where `status` is `reliable`; otherwise use the group named in `report_as`.

| Column | Units | Meaning |
|---|---|---|
| `geo_id` | text | State postal code. |
| `geo_name` | text | State name. |
| `state` | text | State postal code. |
| `indicator` | text | Indicator key. |
| `subgroup` | text | The group, as described above. |
| `window` | text | First and last year of the window, for example `2022-2024`. With `--fill-window` it can span more years than `--window` when years were skipped. |
| `window_end` | year | Last year of the window. |
| `years_used` | text | Years pooled, comma-separated; empty when none had a count. |
| `years_unavailable` | text | Years in the window listed as unavailable with `--unavailable-years` (for example a survey year not collected); empty in the published files. |
| `years_missing_or_suppressed` | text | Other years in the window that were skipped because the count is missing or suppressed (for a combined group, because a member group's count is). Skipped years are never counted as zero. |
| `n_years` | years | Number of years pooled. |
| `numerator` | births | Births with the outcome, summed over `years_used`. Empty when fewer than the minimum number of years have a count. |
| `denominator` | births | Births with a known value for the item, summed over `years_used`. Empty as for `numerator`. |
| `rate` | proportion | `numerator` ÷ `denominator`. Empty when there is no count or no births. |
| `ci_low` | proportion | Lower limit of the 95% interval for `rate` (Wilson; exact Poisson for count indicators). |
| `ci_high` | proportion | Upper limit of the 95% interval. |
| `status` | text | `reliable` (at least `--min-events`, 20 by default, events), `unreliable (<20 events)` (10 to 19 events; the rate is in the file but should not be reported), `suppressed (<10 events)` (fewer than 10), or `too few years with data (<2)` (fewer than `--window` − 1 years with a count; no rate). The thresholds in the text follow the options used. |
| `combined_from` | text | For a combined group, its member groups joined by ` + `; empty for other groups. |
| `report_as` | text | What to report for this row: the group itself when `reliable`, otherwise the first combined group it belongs to that is reliable in the same window (for example `Asian (combined)` for `Korean`), otherwise `insufficient data`. |

## `pooled_comparison.csv`

The latest window compared with the previous window that does not overlap it (2022–2024 with 2019–2021): one row per state, indicator and group that has both windows, in the same order as `pooled_estimates.csv`. When the data cover too few years for two windows, the file has its header row and no data rows.

| Column | Units | Meaning |
|---|---|---|
| `geo_id` | text | State postal code. |
| `geo_name` | text | State name. |
| `state` | text | State postal code. |
| `indicator` | text | Indicator key. |
| `subgroup` | text | The group, as in `pooled_estimates.csv`. |
| `latest_window` | text | The latest window. |
| `latest_rate` | proportion | Its pooled rate, as in `pooled_estimates.csv`; may be shown even when not reliable, so check `change`. |
| `previous_window` | text | The previous window. |
| `previous_rate` | proportion | Its pooled rate. |
| `rate_ratio` | ratio | `latest_rate` ÷ `previous_rate`. Empty unless both windows are reliable. |
| `ci_low` | ratio | Lower limit of the 95% interval for the rate ratio (log scale, binomial variance; Poisson variance 1/a + 1/b for count indicators). |
| `ci_high` | ratio | Upper limit of the 95% interval. |
| `change` | text | `higher` (whole interval above 1), `lower` (whole interval below 1), `no clear change`, or `not compared (an estimate is not reliable)` when either window's `status` is not `reliable`. |
| `latest_years_missing` | text | Years in the latest window not pooled, unavailable and missing or suppressed together, comma-separated; empty when every year was used. |

## Explorer downloads

The [explorer](https://karantejpal12.github.io/perinatal-ews/app.html) offers the tables on screen as CSV files, made in the browser from the published results. Rates are proportions, as everywhere on this page, and an empty cell means not available. Read `geo_id` as text: a spreadsheet that opens the file directly drops the leading zero (`06059` becomes `6059`). Results by mother's race are not in these downloads; they are in `state_race_ytd.csv` and the [pooled state results](#pooled-state-results). `tests/js/ews-tools.test.js` checks that the columns match this page.

### County downloads

**Download this list** (Map & counties tab) has every row that matches the filters, including those beyond the 200 shown. **Download these counties** (States tab) has the counties and indicators shown for the state. Both have one row per county and indicator, in the order shown.

| Column | Units | Meaning |
|---|---|---|
| `geo_id` | text | County FIPS code. |
| `county` | text | County name. |
| `state` | text | State postal code. |
| `year` | year | Target year of the result. |
| `data_status` | text | `final`: county results use CDC's final birth data. |
| `indicator` | text | Indicator key. |
| `indicator_label` | text | Indicator name as shown in the explorer. |
| `indicator_set` | text | `early-warning`, or `added (not yet validated)` for the newer measures. |
| `level` | text | `alert`, `watch`, `stable` or `insufficient data`, for the county total. |
| `rate` | proportion | Observed rate. |
| `expected_rate` | proportion | Rate expected from the county's own history and the national trend. |
| `relative_risk` | ratio | Observed ÷ expected. |
| `denominator` | births or population | What the rate is a share of; see the next column. |
| `denominator_counts` | text | `births`, or `population` for count indicators. |
| `excess_cases` | births | Observed − expected cases, rounded. |
| `sustained` | true/false | Also elevated in the previous year. |
| `forecast_year` | year | Year the forecast is for. Empty when the indicator has no forecast. |
| `forecast_risk` | probability | Forecast chance of an alert or watch in `forecast_year`. |
| `persistent_status` | text | Whether the rate is persistently among the highest (see `persistent_burden.csv`). |
| `years_in_highest_fifth` | years | Years of the last five in the highest fifth of scored counties. |
| `need_and_access` | text | Priority on the need-and-access list (`high` or `review`); empty when the county is not on it. |
| `caveat` | text | Reporting-quality caveat of the indicator, if it has one. |
| `source` | text | Data source. |

### State download

**Download … so far** (States tab) has one row per indicator for the state and year so far, with the full-year outlook.

| Column | Units | Meaning |
|---|---|---|
| `state` | text | State postal code. |
| `state_name` | text | State name. |
| `year` | year | The current year. |
| `through_month` | month number | Last month included; the result covers January to this month. |
| `data_status` | text | `provisional`: revised as more records arrive. |
| `retrieved` | date | Date the data were retrieved from CDC WONDER. |
| `indicator` | text | Indicator key. |
| `indicator_label` | text | Indicator name as shown in the explorer. |
| `level` | text | Status so far: `alert`, `watch`, `stable` or `insufficient data`. |
| `rate` | proportion | Rate so far this year. |
| `expected_rate` | proportion | Rate expected for the same months. |
| `relative_risk` | ratio | Observed ÷ expected. |
| `denominator` | births or population | What the rate is a share of; see the next column. |
| `denominator_counts` | text | `births`, or `population` for count indicators. |
| `projected_rate` | proportion | Projected full-year rate, as in `outlook.csv`. |
| `projected_low80` | proportion | Lower end of its 80% range. |
| `projected_high80` | proportion | Upper end of its 80% range. |
| `p_flag` | probability | Chance the full year is flagged (alert or watch). |
| `p_alert` | probability | Chance the full year is at level `alert`. |
| `backtest_band` | text | Band of chances containing `p_flag` in the outlook's backtest (for example `5–20%`), as shown under each chance on the States tab; empty when the backtest has no row in that band or predates the band table. |
| `backtest_state_indicator_years` | count | State-indicator-years in the backtest whose chance of a flag fell in that band. |
| `backtest_flagged` | count | How many of them were flagged (alert or watch) in the full year. |
| `backtest_share_flagged` | proportion | `backtest_flagged` ÷ `backtest_state_indicator_years`. |
| `full_year` | year | Latest whole year with provisional data, which the next two columns describe. |
| `full_year_level` | text | Status of that whole year. |
| `full_year_rate` | proportion | Rate of that whole year. |
| `caveat` | text | Reporting-quality caveat of the indicator, if it has one. |
| `source` | text | Data source. |
