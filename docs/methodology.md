# Methodology

## Purpose

Public health teams usually learn about a worsening maternal or newborn indicator in a county long after it started, from annual reports that rank counties by level rather than by change. `perinatal-ews` asks a narrower, more actionable question: **is this county doing worse this year than its own recent history and the national trend predict, by more than chance allows?**

## Data model

Every source is converted to a tidy table: one row per county (`geo_id`), year, indicator and subgroup, with a numerator (births with the outcome) and denominator (births with a known value). Subgroup `All` is the county total.

## Indicators

| Key | Definition | Direction |
|---|---|---|
| `late_no_prenatal_care` | Prenatal care began in the 3rd trimester or not at all | higher is worse |
| `preterm_birth` | Under 37 completed weeks, obstetric estimate | higher is worse |
| `low_birth_weight` | Under 2,500 g | higher is worse |
| `gestational_hypertension` | Hypertension first diagnosed in pregnancy | higher is worse |

Indicators are defined in configuration, so new ones (for example, a severe maternal morbidity measure from hospital discharge data) can be added without code changes.

## Detection, for target year T

**Baseline.** For county *c*, pool numerator and denominator over years T−1−B … T−2 (default B = 3), skipping the guard year T−1. Without the guard year, a deterioration that began in T−1 is partly absorbed into the baseline and the alert in T is muted. Counties need at least B−1 baseline years. Using a county's own earlier years as its baseline follows outbreak-detection practice (Farrington et al., 1996).

**Shrinkage.** Let *m* be the pooled all-county baseline rate. Between-county variance of baseline rates is estimated by method of moments (observed weighted variance minus expected sampling variance). Treating county rates as Beta(*km*, *k*(1−*m*)), the prior strength is *k* = *m*(1−*m*)/σ²<sub>between</sub> − 1. The shrunk baseline is

  p̂<sub>c</sub> = (x<sub>c</sub> + *km*) / (n<sub>c</sub> + *k*)

so a county with few births is pulled toward the peer rate and a large county keeps its own. This is the empirical-Bayes estimator used in disease mapping, with the prior fitted to all counties by method of moments (Clayton and Kaldor, 1987; Marshall, 1991).

**Peer trend.** Expected rate in T is p̂<sub>c</sub> × d, where d = (all-county rate in T) / (all-county baseline rate). This removes shifts that affect every county (secular trends, national coding changes) so the system highlights counties that diverge from peers. It can be disabled with `adjust_for_reference_trend: false`.

**Variance.** County-years scatter more than binomial noise allows, and the excess grows with county size. We model

  Var(O − E) = E(1−p) + τ²E² + (n d)² p̂(1−p̂)/(n<sub>c</sub>+*k*) + τ²E²/y<sub>c</sub>

covering binomial noise in T, extra year-to-year variation, sampling error in the baseline and year-to-year error in the baseline (y<sub>c</sub> = baseline years). τ² is estimated by method of moments from the baseline years' residuals, with a correction because each residual is measured against a baseline that includes it. Adding a between-year variance τ² estimated from the data, rather than assuming binomial noise alone, follows the random-effects treatment of overdispersion in funnel plots (Spiegelhalter, 2005).

**Flags.** z = (O − E)/√Var, one-sided in the direction of harm. Benjamini–Hochberg q-values, which control the expected share of false discoveries among the alerts (Benjamini and Hochberg, 1995), are computed across counties within each indicator and subgroup.

- **Alert:** q ≤ 0.05, O/E ≥ 1.10 and O ≥ 20.
- **Watch:** z ≥ 2, O/E ≥ 1.05 and O ≥ 10.
- **Sustained:** z ≥ 2 in both T and T−1.

The relative-risk floors stop very large counties from alerting on changes that are statistically clear but too small to act on.

**Trend.** Annual percent change in odds from a weighted least-squares fit of logit(rate) on year, reported for context.

**Counts per population.** The steps above treat each indicator as a share of births (binomial). An indicator whose config sets `model: count`, such as births per female aged 15–19, is treated as a Poisson count over a population instead: county rates follow a Gamma(*km*, *k*) prior with *k* = *m*/σ²<sub>between</sub> (the shrunk rate keeps the same form), every (1−p) term in the variance is dropped, so Var(O − E) = E + τ²E² + (n d)² p̂/(n<sub>c</sub>+*k*) + τ²E²/y<sub>c</sub>, rates are not capped at 1, and the trend is the annual percent change in the rate from a fit of log(rate) on year weighted by the count. For rare outcomes the two models give nearly the same results. Input files may then have more events than population (a rate above 1) for that indicator only; `perinatal-ews run --config` and `pooled --config` accept them, while for shares of births a numerator above the denominator is still an error. Persistent burden ranks such rates like any other, `--level state` sums events and populations, and state patterns compare pooled events per population. The full-year outlook works on the log rate rather than the log-odds for such indicators (seasonal step, projection and error variances) and simulates the remaining months with Poisson rather than binomial noise; it needs year-to-date denominators that are person-time (the population times the share of the year covered), so that the remaining months have a population of their own. Downloads give such indicators an annual population in every file, so the monthly update scales it to person-time for January to the latest month (population × months ÷ 12); year-so-far rates are then per year, comparable with full-year rates, and rate ratios are unaffected.

Definitions of the four indicators, the birth-certificate items behind them and how missing values are handled are in [indicators.md](indicators.md).

## Persistent burden

Change alerts never flag a county whose rate is high but stable. A separate persistent-burden flag (`perinatal_ews.persistent`, written to `persistent_burden.csv` by `perinatal-ews run`) covers that case, following the persistence criterion of Brown et al. (2020):

- Each year, counties with a known rate are ranked (one county, one rank); the worst quintile is the fifth with the highest rates (lowest for `lower_is_worse` indicators), with ties at the boundary included. Years with fewer than five ranked counties are skipped.
- For each county and indicator, the years among the last five in which the county was in the worst quintile are counted. Three or more makes the county **persistent**; fewer than three ranked years is **insufficient data**. Missing or suppressed years are skipped, never counted as "not worst".
- A persistent county is marked not `reliable` when any of its worst-quintile years rests on fewer than 20 events.

The flag is reported beside change alerts, not merged into them: a county can be persistent and stable, newly alerting without being persistent, or both. Brown et al. also required neighbouring counties to be high; that condition is dropped because public county data identify only counties of 100,000 residents or more. For the same reason, "national" here means the 578 scored counties: a county is ranked against other large counties, not against all US counties.

**Results, 2020–2024** ([`results/2024/persistent_burden.csv`](../results/2024/persistent_burden.csv); shown in the explorer as "Persistently among the highest"). Between 102 and 110 counties are persistent for each indicator (late or no prenatal care 110, preterm birth 107, low birth weight 104, gestational hypertension 102), and 44 to 66 of them were in the highest fifth in all five years. Of the 423 persistent county results, 377 (89%) are stable in 2024 under the change alerts, so the two flags mostly identify different counties. None rests on fewer than 20 events in a worst-quintile year. Persistent gestational hypertension can reflect how completely hospitals in a state record the item as well as how common it is (see Limitations).

## Internal reference group

Change alerts compare a county with its own past and persistent burden ranks it against other counties. A third comparison, from Perinatal Periods of Risk (PPOR), asks how much higher a county's rate is than the rate among its own mothers who are least at risk. `perinatal_ews.reference.reference_comparison` computes it from a tidy table that holds, for each county, year and indicator, the total (`All`) and the reference group (subgroup `PPOR reference`: non-Hispanic White mothers aged 20 or older with at least some college; Gilbert et al., 2022). Each county is compared with its own reference group, not with national rates.

- Years are pooled backwards from the target year, up to five, until the reference group's outcome count (for example, preterm births among reference mothers) reaches the PPOR minimum of 60; the county total is pooled over the same years. Years where either count is missing or suppressed are skipped and listed, never treated as zero.
- If the reference group still has fewer than 60 events, the result is **insufficient data** and no rate or comparison is given.
- The **excess rate** is the county rate minus the reference rate, with the rate ratio and the excess as a share of the county rate. Because the reference group is part of the county total, the two rates are not independent: the 95% interval for the excess is the share of births outside the reference group times the Newcombe score interval for the difference between those other births' rate and the reference rate (Newcombe, 1998).

From the command line, `perinatal-ews reference --input tidy.csv --out out/` writes `out/reference_comparison.csv` with one row per county, indicator and target year (every year in the input, or those given with `--year`, which can be repeated); `--min-events`, `--max-span` and `--reference-subgroup` change the defaults above.

This is code only, tested on synthetic data. The CDC WONDER export filtered to the reference group and the published results are on the [roadmap](ROADMAP.md).

## Subgroups and equity

Detection is repeated within each subgroup present in the data. Separately, for each county and indicator, the highest and lowest reliable subgroup rates are compared (ratio and difference) and shown beside the same gap for all counties combined.

## Monitoring the system

- **Data quality:** counties missing compared with last year, suppressed counts, and denominator changes over 30%.
- **Distribution drift:** population stability index (PSI) of county rates in T against the baseline years. PSI < 0.10 stable, 0.10–0.25 moderate, > 0.25 major. With fewer than 10 areas (for example `run --level state` on a few states) the index cannot be computed and the status is "too few areas". A shift can be a real national trend, which detection adjusts for, or a coding change, which it may not.
- **State-wide patterns:** states where at least 40% of scored counties (minimum 3) are flagged for the same indicator. Detection compares counties with all counties nationally, so a state-wide shift (policy, coverage, or a change in how the state codes a birth-certificate item) can appear as many county flags; these are reported separately for review with the state vital records office.
- **Backtest:** each past year scored as if current. On stable data, alert rates should stay low and steady; a jump with no known cause suggests a data problem.
- **Ground-truth evaluation (synthetic data):** sensitivity overall and by county size, and false-alert rate on unchanged series.

Reporting performance by county size matters because detectors that work well for large urban counties can quietly miss small and rural ones.

## County context

Version 0.3 adds county context (substance use, maternity care access, adult health and social conditions), a cross-validated comparison with similar counties and a need-versus-access review list. See [county_context.md](county_context.md). The learned components (gradient-boosted trees for the forecast and the similar-county comparison, cross-conformal prediction ranges, k-means county types and the Isolation Forest data-quality check) are described in [ml_methods.md](ml_methods.md); their references are listed below.

## Limitations

- Annual county data detect changes a year or more after they begin. Monthly or provisional data would shorten the lag.
- CDC WONDER hides counties under 100,000 residents, which excludes most rural counties from county-level analysis. State vital records offices hold complete data and are the natural partners for deployment.
- Birth certificate items vary in completeness and coding quality between states and over time. Gestational hypertension is the least reliable of the four indicators: in NCHS validation studies against hospital records, the birth-certificate checkbox (which also covers preeclampsia and HELLP syndrome) identified 20–50% of cases in two states (Martin et al., 2013) and 23% in New York City, where 30% of recorded cases were not confirmed (Gregory et al., 2019), and quality varied by hospital. Read its alerts as reflecting reporting practice at least as much as disease; a change in documentation, such as a new electronic record system, can produce an alert. Birth weight and the obstetric estimate of gestational age agreed much better with hospital records, and prenatal care timing had substantial missing data.
- Flags identify where to look, not why. Interpreting them needs local knowledge (a hospital closure, a reporting change, a real clinical shift).
- Effects confined to small rural counties cannot be detected. For example, the fall in adequate prenatal care after rural labor and delivery units close (Radke et al., 2023) affects few births: it is lost within state totals, and the public data have no measure of obstetric services in the mother's county of residence.
- Detection measures change against each county's own history, so a county whose rates are persistently high but stable is not flagged as a change. The separate [persistent-burden flag](#persistent-burden) covers that case; it ranks only the 578 large counties against each other.
- Births with an item unknown or not stated are left out of that indicator's denominator; their number is kept in the `unknown` column at ingest, and `ingest-wonder --unknown-in-denominator` counts them as births without the outcome instead. When the `unknown` column is present, `perinatal-ews run` writes `unknown_sensitivity.csv` (`perinatal_ews.missing`): detection is run both ways and every county whose flag changes between the two choices is listed (with `run --level state`, unknown counts are summed to states along with births, and a state-year's unknown count is missing if any of its counties' is), with its share of births with the item unknown; a county whose unknown count is suppressed becomes insufficient data under the second choice. For gestational hypertension a third variant counts births with the item unknown but eclampsia checked as cases (the `unknown_as_case` rule in the config; the count comes from a second WONDER export grouped also by Eclampsia, passed with `ingest-wonder --unknown-as-case-file`), with the other unknowns still left out; chronic hypertension is not used, since it is not gestational by definition. Because counting unknowns as births without the outcome can only lower the rate, the file also gives an upper bound that counts every birth with the item unknown as a case (`*_upper` columns), so that a rise hidden by cases going unrecorded shows up; it is an extreme bound, not an estimate, and where many births are unknown it will change many flags. Neither variant shows the effect of completeness on other counties through the reference-trend adjustment (a fall in completeness in a few large counties moves the rate of all counties, and so every county's expected rate), so `run` also writes `drift_completeness.csv`: for each indicator, the drift as used by detection, the drift recomputed without the counties whose share of births with the item unknown changed by 2 percentage points or more from their baseline years, the difference, and how many counties and what share of births that leaves out. It is a diagnostic only; detection is unchanged. How much this matters for the published results has not yet been measured, because the published data do not yet include unknown counts (see the [roadmap](ROADMAP.md)). In a national birth-certificate study of maternal hepatitis C, excluding records with the item missing did not change rural-urban differences compared with multiple imputation (Ahrens et al., 2021), but completeness differs by item, state and year, so this cannot be assumed for the indicators used here.

## References

Detection, persistent burden and the internal reference group:

- Benjamini Y, Hochberg Y. Controlling the false discovery rate: a practical and powerful approach to multiple testing. *J R Stat Soc B*. 1995;57(1):289–300.
- Brown CC, Moore JE, Felix HC, Stewart MK, Tilford JM. Geographic hotspots for low birthweight: an analysis of counties with persistently high rates. *Inquiry*. 2020;57. doi:10.1177/0046958020950999.
- Clayton D, Kaldor J. Empirical Bayes estimates of age-standardized relative risks for use in disease mapping. *Biometrics*. 1987;43(3):671–681.
- Farrington CP, Andrews NJ, Beale AD, Catchpole MA. A statistical algorithm for the early detection of outbreaks of infectious disease. *J R Stat Soc A*. 1996;159(3):547–563.
- Gilbert CS, Xaverius PK, Tibbits MK, Sappenfield WM. Refreshing the Perinatal Periods of Risk: a new reference group and nationwide large-county-level analyses. *Matern Child Health J*. 2022;26(12):2396–2406.
- Marshall RJ. Mapping disease and mortality rates using empirical Bayes estimators. *J R Stat Soc C (Appl Stat)*. 1991;40(2):283–294.
- National Center for Health Statistics. Data presentation standards for proportions (reliability of rates based on fewer than 20 events).
- Newcombe RG. Interval estimation for the difference between independent proportions: comparison of eleven methods. *Stat Med*. 1998;17:873–890.
- Spiegelhalter DJ. Funnel plots for comparing institutional performance. *Stat Med*. 2005;24(8):1185–1202.

Data quality and limitations:

- Ahrens KA, Rossen LM, Burgess AR, Palmsten KK, Ziller EC. Rural-urban residence and maternal hepatitis C infection, U.S.: 2010–2018. *Am J Prev Med*. 2021;60(6):820–830.
- Gregory ECW, Martin JA, Argov EL, Osterman MJK. Assessing the quality of medical and health data from the 2003 birth certificate revision: results from New York City. *National Vital Statistics Reports*. 2019;68(8). <https://stacks.cdc.gov/view/cdc/79113>
- Martin JA, Wilson EC, Osterman MJK, Saadi EW, Sutton SR, Hamilton BE. Assessing the quality of medical and health data from the 2003 birth certificate revision: results from two states. *National Vital Statistics Reports*. 2013;62(2). <https://www.cdc.gov/nchs/data/nvsr/nvsr62/nvsr62_02.pdf>
- Radke SM, Smiens L, Ryckman KK, Gruca TS. Closure of labor and delivery units in rural counties is associated with reduced adequacy of prenatal care. *J Rural Health*. 2023;39(4):746–755.

Learned components ([ml_methods.md](ml_methods.md)):

- Arthur D, Vassilvitskii S. k-means++: the advantages of careful seeding. In: *Proceedings of the 18th Annual ACM-SIAM Symposium on Discrete Algorithms*. 2007:1027–1035.
- Friedman JH. Greedy function approximation: a gradient boosting machine. *Ann Stat*. 2001;29(5):1189–1232.
- Hubert L, Arabie P. Comparing partitions. *J Classif*. 1985;2(1):193–218.
- Ke G, Meng Q, Finley T et al. LightGBM: a highly efficient gradient boosting decision tree. In: *Advances in Neural Information Processing Systems 30*. 2017:3146–3154.
- Lei J, G'Sell M, Rinaldo A, Tibshirani RJ, Wasserman L. Distribution-free predictive inference for regression. *J Am Stat Assoc*. 2018;113(523):1094–1111.
- Liu FT, Ting KM, Zhou ZH. Isolation forest. In: *Proceedings of the 8th IEEE International Conference on Data Mining*. 2008:413–422.
- Lloyd SP. Least squares quantization in PCM. *IEEE Trans Inf Theory*. 1982;28(2):129–137.
- Rousseeuw PJ. Silhouettes: a graphical aid to the interpretation and validation of cluster analysis. *J Comput Appl Math*. 1987;20:53–65.
- Vovk V. Cross-conformal predictors. *Ann Math Artif Intell*. 2015;74(1–2):9–28.
- Vovk V, Gammerman A, Shafer G. *Algorithmic Learning in a Random World*. New York: Springer; 2005.
