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

## The explorer and the AI assistant

### What do the map options show?

The "Map shows" list is grouped by the period each option covers. **This year, by state** (updated monthly from CDC's provisional data): *Status so far this year* compares each state's births in the months so far with the same months of earlier years, and *Chance the full year is flagged* shows the outlook (see below). **2024 in detail, by county** (final data, the 578 counties with 100,000 or more residents): *Status in 2024* is the alert, watch or stable result; *Compared with similar counties* says whether a county's 2022–2024 rate is higher or lower than a model predicts for counties with similar health, social and access measures; *Persistently among the highest* counts the years from 2020 to 2024 a county was in the highest fifth; *County type* groups counties with similar profiles; *Drug overdose deaths* and *Need and access* give context for planning; *Unusual data check* marks county-years whose records look atypical and are worth checking with the data provider. **2025 forecast, by county**: *Chance of a 2025 flag* (see below). Grey means not scored, or for overdose deaths no published count (counts of 1 to 9 are suppressed, so grey is not zero). See [county context](county_context.md), [county types](ml_methods.md#county-types-clustering) and the [data-quality check](ml_methods.md#data-quality-check-anomaly-detection).

### What does the "chance of a 2025 flag" mean?

It is a gradient-boosted tree model's estimate of the chance that a county's result for an indicator is flagged (alert or watch) next year, from recent rates, trends, detection scores, county size, payer mix and state-wide changes. It was tested forward in time, on years it had not seen. In that test it was well calibrated where most flags occur: in the fifth of county results with the highest predicted risk, the average prediction was 24.8% and 23.6% were flagged. In the lower four fifths it under-predicted by 1 to 2 percentage points, so a low figure does not mean no risk. It is least reliable for small counties. Each county's "How this was calculated" panel shows the calibration beside its figure. See the [forecast validation](validation.md#next-year-forecast) and the [model card](model_card.md).

### What is the outlook, and why can it differ from the status so far?

The outlook projects each state's full-year rate from the months so far and how the rest of the year has usually differed from the first months in that state, simulates the rest of the year many times and passes every simulated year through the same detection rules. The 80% range holds the middle 80% of simulated full-year rates, and the chance of a flag is the share of simulations ending in an alert or watch. In a backtest that used only January to September of 2021–2025, the 80% ranges contained the actual full-year rate 83.4% of the time. Under each chance of a flag, the States tab shows how the outlook did in that backtest for similar chances: "backtest: 21 of 30 flagged", for example, means that 21 of the 30 state-indicator-years given a chance in the same band (0–5%, 5–20%, 20–50%, 50–80% or 80–100%) were flagged when the full year was complete; hover over it for the band. The AI assistant gives the same figures. The outlook can differ from the status so far because, with more months of births, a gap of the same size becomes statistically clearer, and the rest of the year does not always follow the first months. See the [outlook validation](validation.md#full-year-outlook).

### Can I download the results from the explorer?

Yes. *Download this list (CSV)* above the county list saves every county result that matches the filters, and the States tab has one download for the year so far and one for the state's counties. Each row says whether the data are final or provisional and carries the indicator's reporting caveat. Rates are proportions (0.0823 means 8.23%). The columns are in the [data dictionary](data_dictionary.md#explorer-downloads), and the complete results files are in [`results/`](../results).

### Can I print a state summary or save it as a PDF?

Yes. On the States tab, choose a state and select *Print or save as PDF* (or use the browser's own print command while the States tab is open). The printout opens every section, including how the results were calculated and the tables by mother's race, prints in light colours with the tables at full width, and leaves out the buttons and menus. A heading at the top names the state, says which part is this year's provisional data (and when it was retrieved) and which is the final county data, and gives the date printed and the page's address, so a reader can open the same view. Choose *Save as PDF* as the printer to keep a file; it is named after the state and the latest month of data. The indicator chosen in each table, and the county list's sort and filter, print as they are shown.

### Can I share a link to what I am looking at?

Yes. The address in the browser keeps your choices: the map option and its indicator, the county list's filters, the open county or state, and the indicator set on the States tab. Copy the address, or use a county's share link, and whoever opens it sees the same view. Choices that are still the defaults are left out of the address, and a link with an option the explorer no longer offers opens with the default instead.

### Can I use the map with a keyboard?

Yes. Press Tab to reach the map: it is a single stop, so the next Tab moves on to the county search. Then the arrow keys move to the nearest county (or, on the state maps, the nearest state) in that direction, the area's name and result appear beside it as they do when pointing with a mouse, and Enter or Space opens it. After you open a county from the search or the list, Tab returns to that county on the map. Screen readers announce each area's name and result. The county search and the county list give the same results without the map.

### Can I read the map with colour blindness?

The map's colours are chosen so that every colour in a legend can be told apart from the others, and from the grey of counties that are not scored, with red-green or blue-yellow colour blindness. The tests simulate full protanopia, deuteranopia and tritanopia (Machado, Oliveira and Fernandes, 2009) and require a clear colour difference (CIE 1976 ΔE of at least 9) between every pair, in light and dark mode. The county types use the Okabe-Ito palette, and the shaded scales start at a mid-light blue, so the lowest step is not mistaken for an unscored county. On the status maps, alert areas are also cross-hatched and watch areas hatched (stable areas are plain), with the same patterns in the legend, so the status can be read without colour, including in greyscale print. Every legend entry is also written out, and pointing at an area (or moving to it with the arrow keys) shows its status or value as text.

### How does the AI assistant check its figures?

The assistant answers only from six data tools that read the published results, and each lookup is shown above the answer. After every answer, each figure in it is compared with all the values the tools returned in that turn: it counts as matched if it equals one of them rounded to 0 to 3 decimals, either as given or as a percentage. Years and whole numbers up to 12 are not checked. Figures that cannot be matched are listed under the answer. The check confirms that a number exists in the looked-up data, not that it belongs to the right county or indicator, so confirm important figures on the county pages. See [the AI assistant](ai_assistant.md#guardrails).

### Do I need an API key?

Only for the Ask AI tab. The map, county pages, state view, plain-language briefs and "Run on your data" need no key and no account. The Ask AI tab uses your own Anthropic API key, and its use is billed to the key holder by Anthropic. The [MCP server](mcp_server.md) runs inside an AI assistant you already use, so it needs no key from perinatal-ews.

### Where does my API key go?

Only from your browser to Anthropic (`api.anthropic.com`); the site has no server and never sees it. The key is kept for the browser tab unless you tick "Remember on this device", and "Remove key" deletes it from both. Questions and answers are not stored by perinatal-ews. See [privacy](ai_assistant.md#guardrails).

### Can the assistant analyse my own data?

No. It covers only the published results. To analyse your own file, use the "Run on your data" tab, which runs the full tool inside your browser without uploading the file, or install the Python package.
