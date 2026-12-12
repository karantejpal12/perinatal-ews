# Frequently asked questions

Short answers to the questions health department staff and other readers most often have about the results, with links to the page that gives the details. For what to check when a county or state is flagged, see [Interpreting a flag](interpreting_flags.md).

## About the results

### What does an alert mean?

The rate is higher than the area's own recent history predicts, after allowing for the trend across all areas, by more than chance allows when every area is tested at once. An alert needs a Benjamini–Hochberg q-value of 0.05 or less, a rate at least 1.10 times expected and at least 20 events. A watch flag is a smaller or less certain rise: z of 2 or more, at least 1.05 times expected and at least 10 events. Neither says why the rate rose: a change in how a birth-certificate item is recorded gives the same signal as a change in health. See [what each result means](interpreting_flags.md#what-each-result-means) and the [detection method](methodology.md#detection-for-target-year-t).

### Why is my county not in the results?

County results come from CDC WONDER, which shows only counties with 100,000 or more residents. Smaller counties are combined in each state as "Unidentified Counties" and are not scored. Scoring them needs the NCHS restricted-use natality file, which is on the [roadmap](ROADMAP.md). State results, including the monthly "this year so far" results, cover every birth in the state.

### My county's rate is high, but it is not flagged. Why?

Alerts look for change: a county whose rate has been high for years is "stable" because it is doing what its own history predicts. A separate flag, "persistently among the highest", marks counties in the highest fifth of scored counties in at least three of the last five years. Read the two side by side. See [persistent burden](methodology.md#persistent-burden).

### Many counties in my state are flagged at once. What does that mean?

A state-wide jump is often a change in how the state records a birth-certificate item (a new worksheet, training, or a hospital electronic health record transition) rather than a change in health. The explorer and the bulletin list these as state-wide patterns so they can be checked with the state vital records office first. See [Is it the data?](interpreting_flags.md#1-is-it-the-data)

### Should gestational hypertension flags be read differently?

Yes. The birth-certificate checkbox misses many cases, and how completely it is filled in varies by hospital, so a flag can reflect reporting practice at least as much as a true change. Every gestational hypertension result in the explorer carries this caveat. See [comparability](indicators.md#comparability) and the [limitations](methodology.md#limitations).

### How current are the results?

County results use CDC's final birth data, which arrive about nine months after the year ends. State results are updated every month from CDC's provisional data, with births through the latest complete month; the site shows which months are included and when the data were retrieved. Provisional results are revised as more records arrive. See [keeping perinatal-ews up to date](UPDATING.md).

### Can I see results by race, ethnicity or payer?

County results are also run within Medicaid and privately insured births, because a change confined to one group can be hidden in the county total. Results by mother's race are given at state level with three years pooled, since county groups are usually too small; small groups are combined into labelled broader groups or reported as insufficient data. See [small numbers](small_numbers.md).

### How well does it work?

Every evaluation is collected in [Validation](validation.md): alert rates on historical data, how often known changes injected into synthetic data are found (higher in large counties than in small ones), and how well the next-year forecast and the full-year outlook performed on years they had not seen.

### Can it be used for decisions about individual patients?

No. It is population surveillance that points local teams to where a closer look may be worthwhile. It makes no statement about individual patients and is not a clinical tool.

### Can I run it on my own data?

Yes. CDC WONDER exports can be converted with `perinatal-ews ingest-wonder`, and any other source works once it is in the tidy format of one row per area, year, indicator and subgroup with a numerator and denominator. See [using real data](../README.md#using-real-data-cdc-wonder), or try the demo on synthetic data first with `perinatal-ews demo`.
