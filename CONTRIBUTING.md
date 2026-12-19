# Contributing to perinatal-ews

Questions, corrections and suggestions are welcome, especially from people who work with maternal and newborn health data. You do not need to write code: a clear report of a number that looks wrong is as useful as a fix.

- [Ask a question or report a problem with the data](#report-a-data-issue)
- [Report a bug](#report-a-bug)
- [Propose an indicator](#propose-an-indicator)
- [Change the code or documentation](#change-the-code-or-documentation)

Reports and proposals go in [GitHub issues](https://github.com/karantejpal12/perinatal-ews/issues), which are public. Each kind has a short form that asks for what is needed; you need a free GitHub account.

**Do not post confidential data.** Never put information about an individual patient or birth, or small counts from a restricted or internal file, in an issue or a pull request. Describe the problem in words, or use made-up numbers.

## Report a data issue

First check whether the result is already explained: [Interpreting a flag](docs/interpreting_flags.md) covers what an alert does and does not mean, and the [FAQ](docs/faq.md) covers counties that are not scored, high rates that are not flagged and state-wide clusters. If it still looks wrong, fill in the [data form](https://github.com/karantejpal12/perinatal-ews/issues/new?template=data-question.yml), which asks for:

1. **Where you saw it**: the page or file (for example the explorer, the bulletin or `results/2024/detections.csv`), with a link if there is one.
2. **Which result**: the county or state, indicator, year, and group if it is not all births.
3. **What it shows and what you expected**, with the source of the expected figure (for example a state vital-records report and its page, or a CDC WONDER query).
4. **Definitions, if you know them**: whether your source counts births by the mother's residence or by place of birth, uses final or provisional data, and leaves out births with the item unknown. These are the usual reasons two correct figures differ; [Indicator definitions](docs/indicators.md) gives the ones used here.

Knowing that a hospital or state changed how it records an item is also valuable, even when the figure itself is right: such a change can produce a flag without any change in health.

## Report a bug

Use the [bug form](https://github.com/karantejpal12/perinatal-ews/issues/new?template=bug-report.yml). Give the command or page, what happened, what you expected, the full error message, and your Python version and operating system (or your browser). If the problem needs data to show it, try to reproduce it on the synthetic data, which can be shared freely: `perinatal-ews demo --out out/` writes it to `out/synthetic_tidy.csv`.

## Propose an indicator

Fill in the [indicator form](https://github.com/karantejpal12/perinatal-ews/issues/new?template=indicator-request.yml), which asks these questions. The first three decide whether the indicator can be added.

1. **What is counted, out of which births?** The outcome and the denominator, and the published definition it follows (for example from NCHS).
2. **Is it in public data by county and year?** Name the CDC WONDER natality variable and its categories. Counts of 0 to 9 are suppressed, so a rare outcome will be missing in most counties.
3. **Is it recorded the same way across states and years?** Known under-reporting, and any change in the question or the form.
4. **What would a health department do with a flag?**

### Try it on your own export

An indicator made from a birth-certificate item needs a config file, not code. Save this as `my_config.yaml` and change it to your indicator; the example is hypertension that began before pregnancy:

```yaml
indicators:
  prepregnancy_hypertension:
    set: more
    label: "Hypertension before pregnancy"
    description: "Hypertension diagnosed before this pregnancy"
    direction: higher_is_worse
    wonder:
      group_column: "Pre-pregnancy Hypertension"
      numerator_values: ["Yes"]
      exclude_values: ["Unknown or Not Stated", "Not Reported"]
```

| Setting | Meaning |
|---|---|
| `set` | Use `more`. The next-year forecast, county types and unusual-data check were validated only on the four original indicators, and `more` keeps a new one out of them |
| `label`, `description` | The name and one-line definition readers see |
| `direction` | `higher_is_worse`. Define the outcome so that a higher rate is worse (for example "no first-trimester care", not "first-trimester care"), so that a flag always means the same thing |
| `caveat` (optional) | A known reporting problem, in one or two sentences, to be shown with the results |
| `wonder.group_column` | The column of the CDC WONDER export that holds the item |
| `wonder.numerator_values` | The categories counted as the outcome, spelled exactly as in the export |
| `wonder.exclude_values` | The categories left out of the denominator |

Export the item from CDC WONDER as described in the [README](README.md#using-real-data-cdc-wonder), then run:

```bash
perinatal-ews ingest-wonder --file export.txt --indicator prepregnancy_hypertension --config my_config.yaml --out tidy.csv
perinatal-ews run --input tidy.csv --config my_config.yaml --out out/
```

`ingest-wonder` prints the categories it counted as births without the outcome. Check that list: a misspelled outcome category is counted there without an error, which makes the rate too low.

The alerts and watch flags are in `out/detections.csv` (columns in the [data dictionary](docs/data_dictionary.md)). The HTML bulletin covers only the four original indicators, so none is written for a new indicator on its own.

Rates per population rather than per birth (such as teen births) need `model: count`; see the [methodology](docs/methodology.md).

### What adding it to the tool takes

A pull request that adds an indicator for everyone includes its entry in [`default_config.yaml`](src/perinatal_ews/default_config.yaml), its definition and reporting limits in [docs/indicators.md](docs/indicators.md), and its key in the lists that name every indicator: [`explorer.schema.json`](docs/explorer.schema.json), [`state_race.schema.json`](docs/state_race.schema.json), [`js/ews-tools.js`](js/ews-tools.js) (with the `caveat`, if any) and `tests/test_more_indicators.py`. The published results are updated separately, after the data have been downloaded and reviewed.

## Change the code or documentation

For anything larger than a small fix, open an issue first so the approach can be agreed. Planned work is in the [roadmap](docs/ROADMAP.md).

Set up (Python 3.10 or later; Node.js 20 or later for the JavaScript tests):

```bash
git clone https://github.com/karantejpal12/perinatal-ews
cd perinatal-ews
pip install -e ".[dev,agent]"
```

Run both test suites before opening a pull request. They need no data download or API key, and run automatically on every pull request. The Python suite takes several minutes; while working, run one file, such as `pytest -q tests/test_doc_links.py`.

```bash
pytest -q
node --test tests/js/ews-tools.test.js tests/js/fetch-wonder-more.test.js
```

To see a change to the explorer, run `python -m http.server` in the repository folder and open <http://localhost:8000/app.html>; opening the file directly does not work, because the page has to load its data.

In a pull request:

- Make one change at a time, and say what it changes for someone using the tool.
- Add a test that fails without the change. Use synthetic data (`perinatal_ews.synthetic`), not real records.
- **Say so if any published number changes** (anything in `results/`, or a figure quoted in the documentation). These changes are reviewed separately, so keep them out of other work.
- Update the documentation it affects, and add a line under "Unreleased" in [CHANGELOG.md](CHANGELOG.md). The tests check many figures, links and column names in the documentation against the code and results.
- Do not add raw CDC WONDER exports. Anyone using the data must follow CDC's data use restrictions, including not publishing suppressed counts and not trying to identify individuals.

Contributions are accepted under the project's [MIT licence](LICENSE).
