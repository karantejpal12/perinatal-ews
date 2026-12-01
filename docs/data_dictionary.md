# Data dictionary

What each column in the published results files means, its units, and how missing values appear. Files are comma-separated with a header row. `tests/test_data_dictionary.py` checks that every file documented here exists and that its columns match this page, in order, so a change to a file's columns also has to update this page.

Conventions used throughout:

- **Rates are proportions**, not percentages: 0.0823 means 8.23% of births. Columns ending in `_pct` are percentages.
- `geo_id` is the 5-digit county FIPS code, kept as text so that leading zeros survive (`06059`, not `6059`); read it as a string. `state` is the two-letter postal code.
- An empty cell means the value could not be computed (for example, a suppressed count). It is never a zero.
- `indicator` is the key of an indicator defined in [indicators.md](indicators.md) and the configuration (for example `preterm_birth`). `subgroup` is `All` for the county total, or a group such as `Medicaid` or `Private insurance` (the source of payment for the delivery).

This page covers the main detection files and the [forecast files](#forecast-files) in `results/2024/`, written by `perinatal-ews run`. The other results files (county context, typology, state results by race, the year-so-far files in `results/latest/` and the map files) are still to be documented; see the [roadmap](ROADMAP.md). The JSON files read by the explorer are described by their schemas (for example [explorer.schema.json](explorer.schema.json)).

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
