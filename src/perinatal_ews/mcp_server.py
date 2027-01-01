"""MCP server: lets AI assistants (Claude Desktop, Claude Code and other MCP clients) query the published results.

    pip install "perinatal-ews[agent]"
    perinatal-ews mcp [--results path-or-url] [--county-results path-or-url]

The server is read-only and runs on the user's own computer over stdio. It answers only from the published
state results and 2024 county results (see ``perinatal_ews.agent_tools``), which contain no counts of 9 or
fewer and nothing about individuals. Setup: docs/mcp_server.md.
"""
from __future__ import annotations

from . import agent_tools as T

INSTRUCTIONS = (
    "perinatal-ews: early-warning results for maternal and newborn health indicators in US states, from CDC "
    "provisional natality data. Take every rate, count, ratio and probability from a tool result and cite the "
    "period and retrieval date. A flag is a statistical signal for follow-up, not proof of a real change or its "
    "cause; changes can come from how births are recorded. When a result carries a reporting_caveat (gestational "
    "hypertension), state it in one sentence with the result. Rates ending in _pct are percentages of births; "
    "rates ending in _per_1000 (with a rate_unit) are per 1,000 population, so report them as such, never as "
    "percentages. The county tools (search_counties, get_county, list_counties) cover the 2024 final county data, for counties "
    "with 100,000+ residents; their rates are fractions of births (0.0587 is 5.9%), so give them as percentages, "
    "unless a rate_unit says per 1,000 population. Do not give clinical or individual advice. If the "
    "tools do not have the answer, say so."
)


def build_server(source: str | None = None, county_source: str | None = None):
    """Create the MCP server. State results are loaded once from `source` (path or URL; default: published
    results); county results from `county_source` the first time a county tool is called."""
    try:
        from mcp.server.mcpserver import MCPServer as Server          # mcp >= 2
    except ImportError:
        try:
            from mcp.server.fastmcp import FastMCP as Server          # mcp 1.x
        except ImportError as e:
            raise SystemExit('The MCP server needs the "mcp" package: pip install "perinatal-ews[agent]"') from e

    results = T.load_results(source)
    server = Server("perinatal-ews", instructions=INSTRUCTIONS)

    counties: dict = {}

    def _call(fn, *args, **kwargs):
        try:
            return fn(results, *args, **kwargs)
        except T.ToolError as e:
            return {"error": str(e)}

    def _county(fn, *args, **kwargs):
        if not counties:
            counties.update(T.load_county_results(county_source))
        try:
            return fn(counties, *args, **kwargs)
        except T.ToolError as e:
            return {"error": str(e)}

    @server.tool()
    def data_status() -> dict:
        """How current the results are (period, latest month, retrieval date, sources) and how many states are flagged."""
        return _call(T.data_status)

    @server.tool()
    def list_state_flags(indicator: str | None = None, level: str = "flagged") -> dict:
        """States flagged this year so far. indicator: e.g. 'preterm_birth' or 'Late or no prenatal care' (all if
        omitted). level: 'flagged' (alert or watch), 'alert' or 'watch'. Includes the chance the full year is flagged."""
        return _call(T.list_state_flags, indicator, level)

    @server.tool()
    def get_state(state: str) -> dict:
        """All four indicators for one state (two-letter code or name): this year so far, the last full year and
        the full-year outlook."""
        return _call(T.get_state, state)

    @server.tool()
    def explain_state_flag(state: str, indicator: str) -> dict:
        """What one state's result for one indicator means, how certain it is, the full-year outlook and its track
        record, reliable results by mother's race, and suggested follow-up checks."""
        return _call(T.explain_state_flag, state, indicator)

    @server.tool()
    def outlook_track_record() -> dict:
        """How well the full-year outlook performed when tested on past years."""
        return _call(T.outlook_track_record)

    @server.tool()
    def search_counties(query: str) -> dict:
        """Find counties in the 2024 county results by name and/or state, e.g. "Hampden" or "Fulton, GA". Returns
        FIPS codes (at most 15). Only counties with 100,000+ residents are scored."""
        return {"counties": _county(T.search_counties, query)}

    @server.tool()
    def get_county(fips: str) -> dict:
        """All 2024 results for one county (5-digit FIPS code from search_counties, or "name, ST"): status, rates,
        expected rates, payer subgroups, year-by-year rates, next-year risk and its main factors, comparison with
        similar counties, persistent burden, county context and need-and-access status, with a plain-language brief."""
        return _county(T.get_county, fips)

    @server.tool()
    def list_counties(filter: str = "flagged", state: str | None = None, indicator: str | None = None,
                      limit: int = 25) -> dict:
        """List 2024 county-indicator results matching a filter: 'flagged' (alert or watch), 'alert',
        'subgroup_flag' (Medicaid or private-insurance births flagged), 'high_next_year_risk' (30% or more),
        'stable_but_high_risk', 'need_and_access', 'higher_than_similar', 'unusual_data' or 'persistent_burden'.
        Optionally one state (two-letter code) and one indicator key (e.g. 'preterm_birth'); limit: at most 100."""
        return _county(T.list_counties, filter, state, indicator, limit)

    return server


def main(source: str | None = None, county_source: str | None = None) -> None:
    build_server(source, county_source).run()
