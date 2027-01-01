# Using perinatal-ews from your AI assistant (MCP server)

`perinatal-ews mcp` lets an AI assistant that supports the Model Context Protocol (MCP), such as Claude Desktop or Claude Code, answer questions from the published state and county results. Health department staff can ask, in their own words:

- "Which states are flagged for late or no prenatal care this year?"
- "Explain Wisconsin's prenatal care alert. How likely is the full year to be flagged, and what should we check first?"
- "Which Georgia counties had an alert in 2024?"
- "How current are these data?"

The browser-based **Ask AI** tab in the explorer ([ai_assistant.md](ai_assistant.md)) covers the 2024 county results. The MCP server covers this year's monthly state results and the full-year outlook, and is gaining the Ask AI tab's county tools (so far finding a county, looking up all of its results and listing county results), and works in whichever assistant your organisation already uses.

## Setup

```bash
pip install "perinatal-ews[agent] @ git+https://github.com/karantejpal12/perinatal-ews"
perinatal-ews mcp            # starts the server on stdio; your assistant launches it for you
```

Claude Desktop: add this to `claude_desktop_config.json` (Settings → Developer → Edit config) and restart:

```json
{
  "mcpServers": {
    "perinatal-ews": { "command": "perinatal-ews", "args": ["mcp"] }
  }
}
```

Claude Code: `claude mcp add perinatal-ews -- perinatal-ews mcp`.

By default the server reads the repository copy of `results/latest/latest.json` if you run it from a clone, and otherwise downloads the published file once at start-up. The county tools read `results/2024/explorer.json` the same way, the first time one is used (`--county-results PATH_OR_URL` for another copy). `--results PATH_OR_URL` points it at another copy, for example an agency's own run. Such a copy should match [latest.schema.json](latest.schema.json), the schema of the published file.

## Tools

| Tool | Returns |
|---|---|
| `data_status` | Period covered, latest month available and whether it was used, retrieval date, sources, number of flags |
| `list_state_flags` | Flagged states, optionally for one indicator and level, with the ratio to expected and the chance the full year is flagged |
| `get_state` | All four indicators for one state: this year so far, the last full year and the full-year outlook |
| `explain_state_flag` | What one result means, how the expected rate is set, the outlook and its track record, reliable results by mother's race, what the flag does not mean, and suggested follow-up checks |
| `outlook_track_record` | How the full-year outlook performed on past years |
| `search_counties` | 2024 county results: counties whose name matches (optionally "name, ST"), with FIPS codes, at most 15 |
| `get_county` | 2024 county results: everything for one county (FIPS code or "name, ST"): status, rate and expected rate for each indicator, payer subgroups, rates by year, next-year risk and its main factors, comparison with similar counties, persistent burden, county context and need-and-access status, with the same plain-language brief as the county's page in the explorer |
| `list_counties` | 2024 county results matching a filter (flagged, alert, payer subgroup flagged, high next-year risk, stable but high risk, need and access, higher than similar counties, unusual data, persistent burden), optionally in one state and for one indicator, at most 100 rows |

The three county tools return the same results as the explorer's Ask AI tab for the same question. As there, county rates are fractions of births (0.0587 is 5.9%), except indicators that are counts per population, which are per 1,000 population with a `rate_unit`; the server tells the assistant so.

## Guardrails

- **Read-only and local.** The server runs on your computer, reads the published files and changes nothing. It sends nothing anywhere except the single download of each published file it uses.
- **Numbers come from the data.** Every rate, count, ratio and probability is copied from the published results; the server computes no new estimates. Each answer includes the period, retrieval date and source, and the server instructs the assistant to cite them and to say when the data do not have an answer.
- **No small counts, nothing about individuals.** The published results suppress counts of 9 or fewer, and results by mother's race are returned only where they are based on at least 20 events.
- **Reporting-quality caveat.** Gestational hypertension results carry a `reporting_caveat` (the birth-certificate item caught only 20–50% of cases in national validation studies), and the assistant is asked to state it with the result; see the [methodology](methodology.md), Limitations.
- **Units.** Shares of births are percentages (`rate_pct`, with `births`). Indicators that are counts per population (listed in `count_indicators` in the results file, such as a teen birth rate) are given per 1,000 population (`rate_per_1000`, with `population` and a `rate_unit`), as in the explorer, and the assistant is asked to report them that way.
- **Errors, not guesses.** An unknown state or indicator returns an error listing the valid choices.
- **Framing.** Flags are described as statistical signals for follow-up that can reflect recording changes; the assistant is asked not to give clinical or individual advice.

The assistant's wording is still produced by a language model; confirm important figures in the explorer's state view.

## Testing

`pytest tests/test_agent_tools.py` checks the tools against the published files (flag counts, values, reliable-only race results, errors for unknown input), runs the explorer's own county tools in Node on the same questions and checks that the answers are identical, and, if the `mcp` package is installed, checks that the server lists and runs every tool.
