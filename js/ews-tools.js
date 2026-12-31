/*
 * perinatal-ews data tools, plain-language briefs and a number checker.
 *
 * Used by the explorer (app.html) and by the AI assistant (assistant.js):
 *  - TOOLS: functions the assistant can call. They read only the published
 *    results (results/<year>/explorer.json), so every answer is grounded in the
 *    same numbers as the bulletin.
 *  - countyBrief / stateBrief: deterministic plain-language summaries (no AI
 *    model needed); also given to the assistant as a starting point.
 *  - checkNumbers: lists numbers in an answer that do not appear in any tool
 *    result, so unsupported figures are visible to the reader.
 *
 * Works in the browser (window.EWS) and in Node (module.exports) for tests.
 */
(function (root) {
  'use strict';
  const pct = (x, d = 1) => (x == null ? 'not available' : (100 * x).toFixed(d) + '%');
  const LEVEL_WORD = { alert: 'an alert', watch: 'a watch flag', stable: 'no flag', 'insufficient data': 'not enough data' };

  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const STATE_NAMES = { AL: 'Alabama', AK: 'Alaska', AZ: 'Arizona', AR: 'Arkansas', CA: 'California', CO: 'Colorado', CT: 'Connecticut', DE: 'Delaware', DC: 'District of Columbia', FL: 'Florida', GA: 'Georgia', HI: 'Hawaii', ID: 'Idaho', IL: 'Illinois', IN: 'Indiana', IA: 'Iowa', KS: 'Kansas', KY: 'Kentucky', LA: 'Louisiana', ME: 'Maine', MD: 'Maryland', MA: 'Massachusetts', MI: 'Michigan', MN: 'Minnesota', MS: 'Mississippi', MO: 'Missouri', MT: 'Montana', NE: 'Nebraska', NV: 'Nevada', NH: 'New Hampshire', NJ: 'New Jersey', NM: 'New Mexico', NY: 'New York', NC: 'North Carolina', ND: 'North Dakota', OH: 'Ohio', OK: 'Oklahoma', OR: 'Oregon', PA: 'Pennsylvania', RI: 'Rhode Island', SC: 'South Carolina', SD: 'South Dakota', TN: 'Tennessee', TX: 'Texas', UT: 'Utah', VT: 'Vermont', VA: 'Virginia', WA: 'Washington', WV: 'West Virginia', WI: 'Wisconsin', WY: 'Wyoming', PR: 'Puerto Rico' };
  // Indicator-level reporting-quality caveats (see docs/methodology.md, Limitations). The same text is
  // the `caveat` of the indicator in src/perinatal_ews/default_config.yaml, used by the MCP server.
  const CAVEATS = {
    gestational_hypertension: 'Reporting quality: in national validation studies the birth-certificate item caught only 20–50% of cases, and quality varies by hospital. Read this result as reflecting how hypertension is recorded at least as much as how common it is.',
    prepregnancy_obesity: 'Body mass index is computed from the reported height and pre-pregnancy weight; reported weight tends to be lower than measured weight, so this rate is more likely to be too low than too high.',
    prepregnancy_overweight_obesity: 'Body mass index is computed from the reported height and pre-pregnancy weight; reported weight tends to be lower than measured weight, so this rate is more likely to be too low than too high.',
    gestational_diabetes: 'Nationally, gestational diabetes on birth certificates rose from 6.0% of mothers in 2016 to 8.3% in 2021 (NCHS) and may be under-reported; each county is compared with that national change, not with a fixed past level.',
    smoking_during_pregnancy: 'Self-reported: birth certificates miss some mothers who report smoking in the PRAMS survey, so this rate is more likely to be too low than too high.',
  };
  // {label: caveat} for the given indicator keys that have one, or null if none do.
  function caveatsFor(D, keys) {
    const out = {};
    for (const k of new Set(keys)) if (CAVEATS[k]) out[indLabel(D, k)] = CAVEATS[k];
    return Object.keys(out).length ? out : null;
  }
  function indLabel(D, k) { return (D.indicators && D.indicators[k]) || k; }
  // A label inside a sentence: first letter lower case, acronyms kept ("Low-risk (NTSV) cesarean" -> "low-risk (NTSV) cesarean").
  const lowerLabel = t => String(t).replace(/^[A-Z](?![A-Z])/, c => c.toLowerCase());
  // The four early-warning indicators (core) and the added maternal and child health measures (more).
  // Files built before the measures were added have no indicator_sets: every indicator is then core.
  function indicatorSet(D, set) {
    if (D.indicator_sets) return D.indicator_sets[set] || [];
    return set === 'core' ? Object.keys(D.indicators) : [];
  }
  function findCounty(D, q) {
    if (!q) return null;
    const s = String(q).trim().toLowerCase();
    if (/^\d{5}$/.test(s)) return D.counties.find(c => c.id === s) || null;
    const exact = D.counties.filter(c => `${c.name}, ${c.state}`.toLowerCase() === s);
    if (exact.length) return exact[0];
    const norm = t => t.toLowerCase().replace(/\b(county|parish|borough|city and borough|census area)\b/g, '').replace(/\s+/g, ' ').replace(/ ,/g, ',').trim();
    const qn = norm(s);
    const hits = D.counties.filter(c => norm(`${c.name}, ${c.state}`) === qn);
    if (hits.length === 1) return hits[0];
    const part = D.counties.filter(c => norm(`${c.name}, ${c.state}`).includes(qn));
    return part.length === 1 ? part[0] : null;
  }
  const flagged = e => e && (e.level === 'alert' || e.level === 'watch');
  const subFlagged = e => Object.values((e && e.subgroups) || {}).some(sd => sd.level === 'alert' || sd.level === 'watch');

  // Persistent burden: years among the last five in the highest fifth of scored counties (level, not change).
  function persistentRecord(D, p) {
    return { status: p.status, years_in_highest_fifth: p.years_worst, years_ranked: p.years_ranked, which_years: p.worst_years,
      window: `${D.persistent.window_start}-${D.persistent.window_end}`, rule: `${D.persistent.min_years} or more of the years in the highest fifth of the ${D.counties.length} scored counties = persistent`,
      reliable: p.reliable };
  }

  function countyRecord(D, c) {
    const ind = {};
    for (const [k, e] of Object.entries(c.ind)) {
      const r = v => toolRate(D, k, v);
      ind[indLabel(D, k)] = {
        status_2024: e.level, rate: r(e.rate), expected_rate: r(e.expected), observed_vs_expected: e.rr,
        ...denominatorField(D, k, e.births), excess_cases: e.excess, elevated_previous_year: e.sustained,
        subgroups: e.subgroups && isCountIndicator(D, k) ? Object.fromEntries(Object.entries(e.subgroups).map(([g, sd]) => [g, scaleRates(D, k, sd, ['rate', 'expected'])])) : e.subgroups,
        next_year_risk_of_flag: e.risk ?? null, forecast_main_factors: e.factors || null,
        compared_with_similar_counties: scaleRates(D, k, e.similar, ['rate', 'expected', 'low', 'high']) || null,
        statewide_pattern: (D.state_patterns || []).some(p => p.state === c.state && p.indicator === k),
        rates_by_year: Object.fromEntries(D.years.map((y, i) => [y, r(e.trend[i])])),
      };
      if (CAVEATS[k]) ind[indLabel(D, k)].reporting_caveat = CAVEATS[k];
      if (e.persistent && D.persistent) ind[indLabel(D, k)].persistent_burden = persistentRecord(D, e.persistent);
    }
    return { fips: c.id, county: c.name, state: c.state, data_year: D.year, forecast_year: D.forecast_year,
      indicators: ind, county_context: c.ctx || null, context_median_of_scored_counties: D.context_median || null,
      need_and_access: c.need || null,
      county_type: c.type ? { type: c.type, description: (D.types || {})[c.type] ? D.types[c.type].description : null } : null,
      unusual_data_this_year: c.unusual || null };
  }

  function countyBrief(D, c) {
    const parts = [];
    const flags = Object.entries(c.ind).filter(([, e]) => flagged(e));
    if (flags.length) {
      parts.push(`In ${D.year}, ${c.name}, ${c.state} was flagged for ` + flags.map(([k, e]) =>
        `${lowerLabel(indLabel(D, k))} (${e.level}: ${formatRate(D, k, e.rate)} against ${formatRate(D, k, e.expected)} expected)`).join('; ') + '.');
    } else {
      parts.push(`In ${D.year}, ${c.name}, ${c.state} had no county-wide flags on the ${Object.keys(c.ind).length} indicators scored.`);
    }
    const subs = [];
    for (const [k, e] of Object.entries(c.ind)) for (const [s, sd] of Object.entries(e.subgroups || {}))
      if (sd.level === 'alert' || sd.level === 'watch') subs.push(`${lowerLabel(indLabel(D, k))} among ${s.toLowerCase()} births (${sd.level}, ${formatRate(D, k, sd.rate)})`);
    if (subs.length) parts.push(`Within payer groups: ${subs.join('; ')}.`);
    const sw = Object.keys(c.ind).filter(k => (D.state_patterns || []).some(p => p.state === c.state && p.indicator === k));
    if (sw.length) parts.push(`Many ${c.state} counties were flagged for ${sw.map(k => lowerLabel(indLabel(D, k))).join(' and ')}, so the change may be state-wide or reflect how the state records it.`);
    const risky = Object.entries(c.ind).filter(([, e]) => (e.risk || 0) >= 0.3).sort((a, b) => b[1].risk - a[1].risk);
    if (risky.length) parts.push(`The forecast gives a ${pct(risky[0][1].risk, 0)} chance of a ${D.forecast_year} flag for ${lowerLabel(indLabel(D, risky[0][0]))}.`);
    const hi = Object.entries(c.ind).filter(([, e]) => e.similar && /higher/.test(e.similar.verdict));
    if (hi.length) parts.push(`Compared with counties in similar conditions, ${hi.map(([k, e]) => `${lowerLabel(indLabel(D, k))} is higher (${formatRate(D, k, e.similar.rate)} vs ${formatRate(D, k, e.similar.expected)})`).join('; ')}.`);
    const pers = D.persistent ? Object.entries(c.ind).filter(([, e]) => e.persistent && e.persistent.status === 'persistent') : [];
    if (pers.length) parts.push(`Separately from change flags, its rate was among the highest fifth of the ${D.counties.length} scored counties in ${pers.length > 1 ? 'most years' : `${pers[0][1].persistent.years_worst} of ${pers[0][1].persistent.years_ranked} years`} of ${D.persistent.window_start}–${D.persistent.window_end} for ${pers.map(([k, e]) => `${lowerLabel(indLabel(D, k))}${pers.length > 1 ? ` (${e.persistent.years_worst} of ${e.persistent.years_ranked})` : ''}`).join(', ')}; this is a persistently high level, not a recent change.`);
    if (c.need) parts.push(`Need and access (${c.need.priority === 'high' ? 'high priority' : 'for review'}): ${c.need.reasons}.`);
    if (c.unusual) parts.push(`The machine-learning data check found this county's ${D.year} record unusual (${c.unusual}); confirm the data before acting on its flags.`);
    parts.push('These are statistical flags for local follow-up, not confirmed problems.');
    return parts.join(' ');
  }

  // Counties (and county equivalents) per state in the 2016-2024 natality data: Connecticut's eight
  // historical counties, Alaska after the 2019 Chugach / Copper River split. CDC WONDER shows only
  // counties with 100,000+ residents; the rest are combined per state as "Unidentified Counties".
  const COUNTIES_IN_STATE = { AL: 67, AK: 30, AZ: 15, AR: 75, CA: 58, CO: 64, CT: 8, DE: 3, DC: 1, FL: 67, GA: 159, HI: 5, ID: 44, IL: 102, IN: 92, IA: 99, KS: 105, KY: 120, LA: 64, ME: 16, MD: 24, MA: 14, MI: 83, MN: 87, MS: 82, MO: 115, MT: 56, NE: 93, NV: 17, NH: 10, NJ: 21, NM: 33, NY: 62, NC: 100, ND: 53, OH: 88, OK: 77, OR: 36, PA: 67, RI: 5, SC: 46, SD: 66, TN: 95, TX: 254, UT: 29, VT: 14, VA: 133, WA: 39, WV: 55, WI: 72, WY: 23 };

  /* 95% Wilson interval for a published rate and its births. Events are recovered from the rate
     (published to 4 decimals), so they can be off by a fraction of an event in very large counties.
     Rates on fewer than 20 events are marked unstable (NCHS standard). */
  function rateInterval(rate, births, z = 1.959964) {
    if (rate == null || !births) return null;
    const n = births, k = Math.round(rate * n), p = k / n;
    const den = 1 + z * z / n, centre = (p + z * z / (2 * n)) / den;
    const half = z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den;
    return { events: k, lo: Math.max(0, centre - half), hi: Math.min(1, centre + half), unstable: k < 20 };
  }

  /* Indicators that are counts per population (`model: count` in the config, for example teen births
     per female aged 15-19) rather than shares of births. Files built before such indicators existed
     have no count_indicators: every indicator is then a share of births. */
  function isCountIndicator(D, k) { return !!(D && D.count_indicators && D.count_indicators.includes(k)); }
  // A rate as shown to readers: per 1,000 population for count indicators, otherwise a percentage of births.
  function formatRate(D, k, x, d = 1) {
    if (x == null) return pct(x, d);
    return isCountIndicator(D, k) ? `${(1000 * x).toFixed(d)} per 1,000` : pct(x, d);
  }
  // An interval as shown to readers: "89.5–107.8 per 1,000" or "9.0%–10.7%".
  function formatRange(D, k, lo, hi, d = 1) {
    if (lo == null || hi == null) return pct(null);
    return isCountIndicator(D, k) ? `${(1000 * lo).toFixed(d)}–${(1000 * hi).toFixed(d)} per 1,000` : `${pct(lo, d)}–${pct(hi, d)}`;
  }
  // What the denominator of an indicator counts, for "n births" / "n population" wording.
  function denominatorWord(D, k) { return isCountIndicator(D, k) ? 'population' : 'births'; }
  /* Rates in tool results (for the AI assistant): count indicators per 1,000 population, so the assistant
     quotes the figures readers see in the explorer; shares of births stay proportions (0.093 = 9.3%), as before. */
  const COUNT_RATE_UNIT = 'per 1,000 population (the denominator is the population, not births)';
  function toolRate(D, k, x) { return x == null || !isCountIndicator(D, k) ? x : Math.round(x * 1e6) / 1e3; }
  function scaleRates(D, k, o, fields) {
    if (!o || !isCountIndicator(D, k)) return o;
    const r = { ...o };
    for (const f of fields) if (f in r) r[f] = toolRate(D, k, r[f]);
    return { ...r, rate_unit: COUNT_RATE_UNIT };
  }
  // { births: n } for shares of births; { population: n, rate_unit } for count indicators.
  function denominatorField(D, k, n) { return isCountIndicator(D, k) ? { population: n, rate_unit: COUNT_RATE_UNIT } : { births: n }; }

  // Natural log of the gamma function (Lanczos, g = 7), and the regularized lower incomplete gamma P(a, x).
  const LANCZOS = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059,
    12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
  function logGamma(x) {
    if (x < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * x)) - logGamma(1 - x);
    x -= 1; let a = LANCZOS[0]; const t = x + 7.5;
    for (let i = 1; i < 9; i++) a += LANCZOS[i] / (x + i);
    return 0.5 * Math.log(2 * Math.PI) + (x + 0.5) * Math.log(t) - t + Math.log(a);
  }
  function gammaP(a, x) {
    if (x <= 0) return 0;
    const lead = -x + a * Math.log(x) - logGamma(a);
    if (x < a + 1) {  // series
      let sum = 1 / a, term = sum;
      for (let n = 1; n < 10000; n++) { term *= x / (a + n); sum += term; if (Math.abs(term) < Math.abs(sum) * 1e-15) break; }
      return sum * Math.exp(lead);
    }
    // continued fraction for Q(a, x) (modified Lentz)
    let b = x + 1 - a, c = 1e300, d = 1 / b, h = d;
    for (let i = 1; i < 10000; i++) {
      const an = -i * (i - a); b += 2;
      d = an * d + b; if (Math.abs(d) < 1e-300) d = 1e-300;
      c = b + an / c; if (Math.abs(c) < 1e-300) c = 1e-300;
      d = 1 / d; const del = d * c; h *= del; if (Math.abs(del - 1) < 1e-15) break;
    }
    return 1 - Math.exp(lead) * h;
  }
  // Quantile of the gamma(shape, 1) distribution, by bisection on P.
  function gammaQuantile(p, shape) {
    let lo = 0, hi = shape + 20 * Math.sqrt(shape) + 20;
    for (let i = 0; i < 200; i++) { const mid = (lo + hi) / 2; if (gammaP(shape, mid) < p) lo = mid; else hi = mid; }
    return (lo + hi) / 2;
  }

  /* 95% exact Poisson (gamma) interval for a rate per population, as in perinatal_ews.pooling for
     indicators with `model: count`: events k, lower limit gamma(k).ppf(0.025) / population and upper
     limit gamma(k + 1).ppf(0.975) / population. Rates can exceed 1, so nothing is capped. */
  function poissonInterval(rate, population, alpha = 0.05) {
    if (rate == null || !population) return null;
    const k = Math.round(rate * population);
    const lo = k === 0 ? 0 : gammaQuantile(alpha / 2, k) / population;
    const hi = gammaQuantile(1 - alpha / 2, k + 1) / population;
    return { events: k, lo, hi, unstable: k < 20 };
  }
  // The interval that fits the indicator: exact Poisson for counts per population, Wilson for shares of births.
  function indicatorInterval(D, k, rate, n) {
    return isCountIndicator(D, k) ? poissonInterval(rate, n) : rateInterval(rate, n);
  }

  // A year-so-far state result (latest.json) for tool results: count indicators per 1,000 population.
  function latestRecord(L, k, e) {
    if (!isCountIndicator(L, k)) return e;
    const { births, ...rest } = scaleRates(L, k, e, ['rate', 'expected', 'full_year_rate']);
    return { ...rest, population: births, ...(e.outlook ? { outlook: scaleRates(L, k, e.outlook, ['proj', 'lo', 'hi']) } : {}) };
  }

  function stateSummary(D, st) {
    const cs = D.counties.filter(c => c.state === st);
    if (!cs.length) return null;
    const by = {};
    for (const k of Object.keys(D.indicators)) {
      const es = cs.map(c => c.ind[k]).filter(Boolean);
      by[indLabel(D, k)] = { counties_scored: es.length, alerts: es.filter(e => e.level === 'alert').length,
        watch: es.filter(e => e.level === 'watch').length,
        high_next_year_risk: es.filter(e => (e.risk || 0) >= 0.3).length };
      if (D.persistent) by[indLabel(D, k)].persistently_among_highest = es.filter(e => e.persistent && e.persistent.status === 'persistent').length;
    }
    return {
      state: st, data_year: D.year, counties: cs.length, counties_in_state: COUNTIES_IN_STATE[st] ?? null,
      counties_not_scored: COUNTIES_IN_STATE[st] != null ? Math.max(0, COUNTIES_IN_STATE[st] - cs.length) : null, by_indicator: by,
      statewide_patterns: (D.state_patterns || []).filter(p => p.state === st).map(p => ({ indicator: indLabel(D, p.indicator),
        counties_flagged: p.flagged, counties: p.counties, state_rate_baseline: toolRate(D, p.indicator, p.rate_before), state_rate_now: toolRate(D, p.indicator, p.rate_now),
        ...(isCountIndicator(D, p.indicator) ? { rate_unit: COUNT_RATE_UNIT } : {}) })),
      need_and_access: cs.filter(c => c.need).map(c => ({ county: c.name, fips: c.id, priority: c.need.priority, reasons: c.need.reasons })),
      year_to_date_provisional: D.latest && D.latest.states_data[st] ? { period: D.latest.ytd_label, latest_month_available: D.latest.latest_month_available,
        retrieved: D.latest.updated, indicators: Object.fromEntries(Object.entries(D.latest.states_data[st].ind).map(([k, e]) => [indLabel(D, k), latestRecord(D.latest, k, e)])) } : null,
      flagged_counties: cs.filter(c => Object.values(c.ind).some(flagged)).map(c => ({ county: c.name, fips: c.id,
        flags: Object.entries(c.ind).filter(([, e]) => flagged(e)).map(([k, e]) => `${indLabel(D, k)} (${e.level})`) })),
      reporting_caveats: caveatsFor(D, Object.keys(D.indicators)),
    };
  }

  function stateBrief(D, st) {
    const s = stateSummary(D, st); if (!s) return '';
    // Totals are kept per set, so the long-standing four-indicator count does not change when measures are added.
    const sum = (set, f) => indicatorSet(D, set).map(k => s.by_indicator[indLabel(D, k)]).filter(Boolean).reduce((a, b) => a + b[f], 0);
    const tot = sum('core', 'alerts'), tw = sum('core', 'watch');
    const more = indicatorSet(D, 'more'), mt = sum('more', 'alerts'), mw = sum('more', 'watch');
    const parts = [`${STATE_NAMES[st] || st}: ${plural(s.counties, 'county', 'counties')} with 100,000+ residents ${s.counties === 1 ? 'was' : 'were'} scored for ${D.year}, with ${plural(tot, 'alert', 'alerts')} and ${plural(tw, 'watch flag', 'watch flags')} across the ${indicatorSet(D, 'core').length === 4 ? 'four early-warning indicators' : 'indicators'}` +
      (more.length ? `, and ${plural(mt, 'alert', 'alerts')} and ${plural(mw, 'watch flag', 'watch flags')} across the ${plural(more.length, 'added maternal and child health measure', 'added maternal and child health measures')}.` : '.')];
    const top = Object.entries(s.by_indicator).filter(([, v]) => v.alerts + v.watch > 0).sort((a, b) => (b[1].alerts + b[1].watch) - (a[1].alerts + a[1].watch));
    if (s.counties_not_scored) parts.push(`The other ${plural(s.counties_not_scored, 'county', 'counties')} of ${s.counties_in_state} ${s.counties_not_scored === 1 ? 'has' : 'have'} fewer than 100,000 residents and ${s.counties_not_scored === 1 ? 'is' : 'are'} not reported separately by CDC WONDER, so ${s.counties_not_scored === 1 ? 'it is' : 'they are'} not covered by the county results.`);
    if (tot + tw + mt + mw === 0) parts.push('No flag means no change from each county\'s own recent history was detected; it does not mean there is no concern, and a rate can stay high without being flagged.');
    if (top.length) parts.push('Most flags: ' + top.map(([k, v]) => `${lowerLabel(k)} (${plural(v.alerts, 'alert', 'alerts')}, ${v.watch} watch)`).join('; ') + '.');
    for (const p of (D.state_patterns || []).filter(q => q.state === st)) parts.push(`State-wide pattern in ${lowerLabel(indLabel(D, p.indicator))}: ${p.flagged} of ${p.counties} counties flagged; state rate ${formatRate(D, p.indicator, p.rate_before)} at baseline, ${formatRate(D, p.indicator, p.rate_now)} now. Check with the state vital records office whether recording changed.`);
    if (s.year_to_date_provisional) {
      const y = s.year_to_date_provisional, L = D.latest, fl = Object.entries(L.states_data[st].ind).filter(([, e]) => e.level === 'alert' || e.level === 'watch');
      parts.push(fl.length ? `Provisional data for ${y.period}: ${fl.map(([k, e]) => `${indLabel(D, k).toLowerCase()} ${e.level} (${formatRate(L, k, e.rate)} vs ${formatRate(L, k, e.expected)} expected)`).join('; ')}.`
        : `Provisional data for ${y.period} show no state-wide flags.`);
    }
    if (s.need_and_access.length) parts.push(`${s.need_and_access.length} ${s.need_and_access.length === 1 ? 'county is' : 'counties are'} on the need-and-access review list${s.need_and_access.some(n => n.priority === 'high') ? ', including high-priority ' + s.need_and_access.filter(n => n.priority === 'high').map(n => n.county).join(', ') : ''}.`);
    return parts.join(' ');
  }

  const LIST_FILTERS = ['flagged', 'alert', 'subgroup_flag', 'high_next_year_risk', 'stable_but_high_risk', 'need_and_access', 'higher_than_similar', 'unusual_data', 'persistent_burden'];

  function listCounties(D, a = {}) {
    const lim = Math.min(Number(a.limit) || 25, 100);
    const f = a.filter || 'flagged';
    const st = a.state ? String(a.state).toUpperCase() : null;
    // An unknown filter, indicator or state is an error, so it is not reported as "no counties match".
    if (!LIST_FILTERS.includes(f)) return { error: `Unknown filter "${a.filter}". Use one of: ${LIST_FILTERS.join(', ')}.` };
    if (a.indicator && !(a.indicator in D.indicators)) return { error: `Unknown indicator "${a.indicator}". Use one of: ${Object.keys(D.indicators).join(', ')}.` };
    if (st && !(st in STATE_NAMES)) return { error: `Unknown state "${a.state}". Use a two-letter state code.` };
    const rows = [];
    for (const c of D.counties) {
      if (st && c.state !== st) continue;
      for (const [k, e] of Object.entries(c.ind)) {
        if (a.indicator && k !== a.indicator) continue;
        const ok = f === 'alert' ? e.level === 'alert' : f === 'flagged' ? flagged(e)
          : f === 'subgroup_flag' ? subFlagged(e) : f === 'high_next_year_risk' ? (e.risk || 0) >= 0.3
          : f === 'stable_but_high_risk' ? e.level === 'stable' && (e.risk || 0) >= 0.25
          : f === 'need_and_access' ? !!c.need && (flagged(e) || subFlagged(e) || (e.risk || 0) >= 0.3)
          : f === 'higher_than_similar' ? !!(e.similar && /higher/.test(e.similar.verdict))
          : f === 'unusual_data' ? !!c.unusual
          : f === 'persistent_burden' ? !!(e.persistent && e.persistent.status === 'persistent') : false;
        if (ok) rows.push({ key: k, county: c.name, state: c.state, fips: c.id, indicator: indLabel(D, k), status: e.level,
          rate: e.rate, expected_rate: e.expected, observed_vs_expected: e.rr, next_year_risk: e.risk ?? null,
          similar_counties_rate: e.similar ? e.similar.expected : null, need_priority: c.need ? c.need.priority : null,
          years_in_highest_fifth: e.persistent ? e.persistent.years_worst : null });
      }
    }
    const key = { alert: 0, watch: 1, stable: 2 };   // 'insufficient data' after these
    rows.sort((x, y) => f === 'persistent_burden' ? (y.years_in_highest_fifth - x.years_in_highest_fifth) || ((y.rate || 0) - (x.rate || 0))
      : f.includes('risk') ? (y.next_year_risk || 0) - (x.next_year_risk || 0)
      : ((key[x.status] ?? 3) - (key[y.status] ?? 3)) || ((y.observed_vs_expected || 0) - (x.observed_vs_expected || 0)));
    // Sorted on the stored rates; count indicators are then given per 1,000 population.
    const shown = rows.slice(0, lim).map(r => r.key && isCountIndicator(D, r.key)
      ? (({ key, ...x }) => scaleRates(D, key, x, ['rate', 'expected_rate', 'similar_counties_rate']))(r)
      : (({ key, ...x }) => x)(r));
    const out = { total_matching: rows.length, showing: shown.length, rows: shown };
    if (st && !D.counties.some(c => c.state === st)) out.note = `No county in ${STATE_NAMES[st]} is scored: only counties with 100,000+ residents are identified in the public data.`;
    const cav = caveatsFor(D, Object.keys(D.indicators).filter(k => shown.some(r => r.indicator === indLabel(D, k))));
    if (cav) out.reporting_caveats = cav;
    return out;
  }

  function nationalSummary(D) {
    const by = {};
    for (const k of Object.keys(D.indicators)) {
      const es = D.counties.map(c => c.ind[k]).filter(Boolean);
      by[indLabel(D, k)] = { alerts: es.filter(e => e.level === 'alert').length, watch: es.filter(e => e.level === 'watch').length };
    }
    return { data_year: D.year, forecast_year: D.forecast_year, counties: D.counties.length, years: D.years,
      by_indicator: by, statewide_patterns: (D.state_patterns || []).map(p => ({ state: p.state, indicator: indLabel(D, p.indicator), flagged: p.flagged, counties: p.counties })),
      persistently_among_highest: D.persistent ? { window: `${D.persistent.window_start}-${D.persistent.window_end}`,
        counties_by_indicator: Object.fromEntries(Object.entries(D.persistent.persistent_counties).map(([k, n]) => [indLabel(D, k), n])) } : null,
      need_and_access_counties: D.counties.filter(c => c.need).length,
      need_and_access_high_priority: D.counties.filter(c => c.need && c.need.priority === 'high').map(c => `${c.name}, ${c.state}`),
      forecast_validation: D.forecast_metrics || null, similar_county_model_fit: D.benchmark_quality || null,
      county_types: D.types || null, county_types_quality: D.types_quality || null,
      reporting_caveats: caveatsFor(D, Object.keys(D.indicators)),
      sources: [D.source, D.context_source].filter(Boolean) };
  }

  const METHOD = {
    detection: 'Each county is compared with its own pooled rate over three baseline years (skipping the year just before), shrunk toward the all-county rate for small counties (empirical Bayes) and scaled by the national trend. Alerts need a Benjamini-Hochberg q <= 0.05, observed/expected >= 1.10 and at least 20 events; watch flags need z >= 2 and a ratio >= 1.05. Payer subgroups (Medicaid, private insurance) are tested the same way.',
    forecast: 'A gradient-boosted tree model predicts whether each county will be flagged next year from recent rates, trends, detection scores, size, payer mix and state-wide changes. It is validated forward in time (trained only on earlier years) against logistic regression and persistence baselines. County context did not clearly improve it, so it is not used in the forecast.',
    similar_counties: 'A gradient-boosted regression model predicts each county\'s 2022-2024 rate from its health, social, overdose and access context alone, using 5-fold cross-validation so no county is judged by a model that saw it. Rates well above the prediction are "higher than similar counties".',
    need_and_access: 'Counties with a perinatal flag (or next-year risk >= 30%) plus a top-quarter overdose death rate, thin treatment access for pregnant/postpartum patients (no or bottom-quarter facilities offering buprenorphine or methadone, accepting Medicaid, with a pregnancy programme), or thin delivery capacity. High priority = high overdose burden and thin treatment access.',
    county_types: 'Unsupervised k-means clustering groups the 578 counties into peer types by recent indicator levels, county size, adult health, social conditions, overdose burden and treatment access. The number of types was chosen by silhouette score and checked for stability on 50 bootstrap resamples (adjusted Rand index). Types are a summary of a continuum, not sharp categories.',
    data_anomalies: 'An Isolation Forest (unsupervised anomaly detection) scores every county-year record; the 2% least typical are flagged, with the features that make them unusual. It complements the rule that flags births changing by more than 30%: on synthetic data with injected errors it found about two-thirds of single-indicator errors the rule misses, with 0.5% false flags.',
    prediction_ranges: 'For the similar-county comparison, each county gets a 90% range for counties like it, from cross-conformal prediction on normalised residuals. Counties outside the range are higher or lower than similar counties. On the real data the ranges contained 90-91% of counties.',
    persistent_burden: 'Separately from change alerts, each year the scored counties are ranked by rate; a county in the highest fifth in 3 or more of the last 5 years is persistently among the highest (after Brown CC et al., Inquiry 2020). It describes the level of the rate, not a change: a county can be stable and persistently high. Only large counties are ranked against each other, and the neighbouring-county condition of the original method is dropped because public data identify only counties of 100,000+ residents.',
    added_measures: 'Besides the four early-warning indicators (late or no prenatal care, preterm birth, low birth weight, gestational hypertension), the explorer covers added maternal and child health measures from the same birth certificates: no first-trimester prenatal care, obesity and overweight or obesity before pregnancy, gestational diabetes, smoking during pregnancy and low-risk (NTSV) cesarean. Each is a share of births with the item recorded, framed so that higher is worse, and goes through the same change detection, persistent-burden ranking and similar-county comparison. They have no next-year forecast, county types or need-and-access review, which were built and tested on the four indicators only. Body mass index and smoking are self-reported and tend to be under-reported.',
    limitations: 'County data come from CDC WONDER natality for counties with 100,000+ residents; counts of 9 or fewer are suppressed. Flags are statistical leads, not confirmed problems. Context measures describe places, not people, and are associations, not causes. The tool is not for clinical or individual decisions.',
  };

  const TOOLS = [
    { name: 'search_counties', description: 'Find counties by name and/or state. Returns FIPS codes. Use before get_county when you only have a name.',
      input_schema: { type: 'object', properties: { query: { type: 'string', description: 'County name, optionally with state, e.g. "Hampden" or "Fulton, GA"' } }, required: ['query'] },
      run: (D, a) => { const s = String(a.query || '').toLowerCase().replace(/ county| parish/g, '').trim();
        const [n, st] = s.split(',').map(x => x && x.trim());
        return D.counties.filter(c => c.name.toLowerCase().includes(n || '') && (!st || c.state.toLowerCase() === st)).slice(0, 15).map(c => ({ fips: c.id, county: c.name, state: c.state })); } },
    { name: 'get_county', description: 'All results for one county: 2024 status, rates, expected rates, payer subgroups, year-by-year rates, next-year risk and its main factors, comparison with similar counties, persistent burden (years in the highest fifth of counties, 2020-2024), county context (overdose, treatment, hospitals, adult health, poverty) and need-and-access status. Also returns a plain-language brief.',
      input_schema: { type: 'object', properties: { fips: { type: 'string', description: '5-digit county FIPS code' } }, required: ['fips'] },
      run: (D, a) => { const c = findCounty(D, a.fips); return c ? { ...countyRecord(D, c), plain_language_brief: countyBrief(D, c) } : { error: 'County not found. Use search_counties. Only counties with 100,000+ residents are included.' }; } },
    { name: 'list_counties', description: 'List county-indicator results matching a filter, optionally within one state and/or indicator.',
      input_schema: { type: 'object', properties: {
        filter: { type: 'string', enum: LIST_FILTERS },
        state: { type: 'string', description: 'Two-letter state code' },
        indicator: { type: 'string', enum: ['late_no_prenatal_care', 'preterm_birth', 'low_birth_weight', 'gestational_hypertension',
          'no_first_trimester_care', 'prepregnancy_obesity', 'prepregnancy_overweight_obesity', 'gestational_diabetes',
          'smoking_during_pregnancy', 'ntsv_cesarean'], description: 'Indicators present in the data are listed by national_summary' },
        limit: { type: 'integer', description: 'Max rows (default 25, max 100)' } }, required: ['filter'] },
      run: (D, a) => listCounties(D, a) },
    { name: 'state_summary', description: 'Summary for one state: flags by indicator, state-wide patterns, need-and-access counties and flagged counties, plus a plain-language brief.',
      input_schema: { type: 'object', properties: { state: { type: 'string', description: 'Two-letter state code' } }, required: ['state'] },
      run: (D, a) => { const st = String(a.state || '').toUpperCase(); const s = stateSummary(D, st); return s ? { ...s, plain_language_brief: stateBrief(D, st) } : { error: 'No scored counties in that state.' }; } },
    { name: 'national_summary', description: 'National overview: flags by indicator, state-wide patterns, need-and-access counts, forecast validation metrics, model fit of the similar-county comparison and data sources.',
      input_schema: { type: 'object', properties: {} }, run: D => nationalSummary(D) },
    { name: 'method_info', description: 'How a part of perinatal-ews works, and its limitations.',
      input_schema: { type: 'object', properties: { topic: { type: 'string', enum: Object.keys(METHOD) } }, required: ['topic'] },
      run: (D, a) => ({ topic: a.topic, text: METHOD[a.topic] || 'Unknown topic.' }) },
  ];

  /* Numbers in an answer that do not appear in any tool result (after rounding). Years, small integers and
     the unit of a rate ("per 1,000") are ignored. */
  function checkNumbers(answer, toolResults) {
    const known = new Set();
    const add = v => {
      if (typeof v !== 'number' || !isFinite(v)) return;
      [v, v * 100].forEach(x => { for (const d of [0, 1, 2, 3]) known.add(Number(x.toFixed(d))); known.add(Math.round(x)); });
    };
    const walk = o => { if (o == null) return; if (typeof o === 'number') add(o); else if (typeof o === 'string') (o.match(/-?\d[\d,]*\.?\d*/g) || []).forEach(t => add(Number(t.replace(/,/g, '')))); else if (typeof o === 'object') Object.values(o).forEach(walk); };
    toolResults.forEach(walk);
    const out = [];
    const re = /(-?\d[\d,]*\.?\d*)\s*(%|×|x\b)?/g; let m;
    while ((m = re.exec(answer))) {
      const raw = m[1].replace(/,$/, ''); const n = Number(raw.replace(/,/g, ''));
      if (!isFinite(n)) continue;
      if (!m[2] && Number.isInteger(n) && (n <= 12 || (n >= 1990 && n <= 2035))) continue;
      if (!m[2] && /\bper\s+$/i.test(answer.slice(0, m.index))) continue;  // the unit of "13.5 per 1,000", not a figure
      const ok = known.has(n);  // known holds every value rounded to 0-3 decimals, as a percentage and as-is
      if (!ok) out.push(m[0].trim());
    }
    return [...new Set(out)];
  }

  /* ---------- CSV downloads (explorer) ----------
     Columns are documented in docs/data_dictionary.md#explorer-downloads, and a test keeps the two in line.
     As in the published results files, rates are proportions and an empty cell means not available. Every
     row carries its data status and indicator caveat, so a figure keeps its context once it leaves the page. */
  function toCsv(columns, rows) {
    const cell = v => { const t = v == null ? '' : String(v); return /[",\r\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };
    return [columns, ...rows.map(r => columns.map(c => r[c]))].map(r => r.map(cell).join(',')).join('\r\n') + '\r\n';
  }
  const COUNTY_CSV = ['geo_id', 'county', 'state', 'year', 'data_status', 'indicator', 'indicator_label', 'indicator_set', 'level', 'rate', 'expected_rate',
    'relative_risk', 'denominator', 'denominator_counts', 'excess_cases', 'sustained', 'forecast_year', 'forecast_risk', 'persistent_status', 'years_in_highest_fifth',
    'need_and_access', 'caveat', 'source'];
  // rows: [{ c: county, k: indicator key }], in the order shown on the page.
  function countyCsv(D, rows) {
    const more = new Set(indicatorSet(D, 'more'));
    return toCsv(COUNTY_CSV, rows.filter(({ c, k }) => c.ind[k]).map(({ c, k }) => {
      const e = c.ind[k], p = e.persistent || {};
      return { geo_id: c.id, county: c.name, state: c.state, year: D.year, data_status: 'final', indicator: k, indicator_label: indLabel(D, k),
        indicator_set: more.has(k) ? 'added (not yet validated)' : 'early-warning', level: e.level, rate: e.rate, expected_rate: e.expected, relative_risk: e.rr,
        denominator: e.births, denominator_counts: denominatorWord(D, k), excess_cases: e.excess, sustained: e.sustained,
        forecast_year: e.risk == null ? null : D.forecast_year, forecast_risk: e.risk, persistent_status: p.status, years_in_highest_fifth: p.years_worst,
        need_and_access: c.need ? c.need.priority : null, caveat: CAVEATS[k], source: D.source };
    }));
  }
  const STATE_CSV = ['state', 'state_name', 'year', 'through_month', 'data_status', 'retrieved', 'indicator', 'indicator_label', 'level', 'rate', 'expected_rate',
    'relative_risk', 'denominator', 'denominator_counts', 'projected_rate', 'projected_low80', 'projected_high80', 'p_flag', 'p_alert',
    'backtest_band', 'backtest_state_indicator_years', 'backtest_flagged', 'backtest_share_flagged', 'full_year', 'full_year_level', 'full_year_rate', 'caveat', 'source'];
  // One state's year-so-far table (latest.json), one row per indicator. The backtest
  // columns describe the band of the outlook backtest containing p_flag (outlookBand),
  // as shown under each chance on the States tab; empty when there is none.
  function stateLatestCsv(D, L, st) {
    const S = L.states_data[st] || { ind: {} };
    return toCsv(STATE_CSV, Object.keys(D.indicators).filter(k => S.ind[k]).map(k => {
      const e = S.ind[k], o = e.outlook || {}, b = outlookBand(L.outlook_backtest, o.p_flag) || {};
      return { state: st, state_name: STATE_NAMES[st], year: L.ytd_year, through_month: L.ytd_through_month, data_status: 'provisional', retrieved: L.updated,
        indicator: k, indicator_label: indLabel(D, k), level: e.level, rate: e.rate, expected_rate: e.expected, relative_risk: e.rr, denominator: e.births,
        denominator_counts: denominatorWord(L, k), projected_rate: o.proj, projected_low80: o.lo, projected_high80: o.hi, p_flag: o.p_flag, p_alert: o.p_alert,
        backtest_band: b.range, backtest_state_indicator_years: b.n, backtest_flagged: b.flags, backtest_share_flagged: b.observed,
        full_year: e.full_year_level ? L.full_year_provisional : null, full_year_level: e.full_year_level, full_year_rate: e.full_year_rate,
        caveat: CAVEATS[k], source: L.sources && L.sources.provisional };
    }));
  }

  // Keyboard movement on the map. `points` holds each area's centre in screen
  // order (x to the right, y downwards), or null for an area that is hidden.
  // An arrow key moves to the closest area whose centre lies that way, within
  // about 63 degrees of the arrow's direction if one does, otherwise anywhere
  // on that side; a sideways step counts double, so the move follows the
  // arrow. Returns the index to move to, or -1 when nothing lies that way.
  const MAP_DIR = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1] };
  function nextMapArea(points, from, key) {
    const d = MAP_DIR[key], a = points[from];
    if (!d || !a) return -1;
    let best = -1, bestScore = Infinity, inCone = false;
    points.forEach((b, i) => {
      if (!b || i === from) return;
      const dx = b[0] - a[0], dy = b[1] - a[1];
      const along = dx * d[0] + dy * d[1], side = Math.abs(dx * d[1] - dy * d[0]);
      if (along <= 0) return;
      const cone = side <= 2 * along, score = along + 2 * side;
      if ((cone && !inCone) || (cone === inCone && score < bestScore)) { best = i; bestScore = score; inCone = cone; }
    });
    return best;
  }
  // Where keyboard focus starts on the map: the area nearest the top-left corner.
  function firstMapArea(points) {
    let best = -1, bestScore = Infinity;
    points.forEach((p, i) => { if (p && p[0] + p[1] < bestScore) { best = i; bestScore = p[0] + p[1]; } });
    return best;
  }

  // Map colours. Every colour in a legend stays distinguishable from the others
  // (and from "Not scored") with full red-green or blue-yellow colour blindness:
  // tests/js/ews-tools.test.js simulates each and requires a colour difference
  // (CIE 1976) of at least 9. The county types use the Okabe-Ito palette. The
  // shaded scale starts at a mid-light blue so that its lowest step is not
  // mistaken for an unscored area. notScored and noData are the page's
  // --surface-2 and --nodata colours, in light and dark mode.
  const MAP_COLOURS = {
    alert: '#d03b3b', watch: '#e2a03a', stable: '#9cc9a3',
    higher: '#c2410c', lower: '#2a78d6', inline: '#c9d3df',
    high: '#d03b3b', review: '#e2a03a',
    types: ['#0072b2', '#e69f00', '#56b4e9', '#009e73', '#d55e00', '#cc79a7', '#f0e442', '#5b6b7a'],
    ramp: ['#c6dbef', '#0b4f9c'],
    notScored: { light: '#eef1f5', dark: '#22262d' }, noData: { light: '#b9bcc2', dark: '#4a4f58' },
  };
  // Shaded scale for values from 0 to 1 (clamped), as a hex colour.
  function mapRamp(t) {
    const x = Math.max(0, Math.min(1, Number(t) || 0));
    const [a, b] = MAP_COLOURS.ramp.map(h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)));
    return '#' + a.map((v, i) => Math.round(v + (b[i] - v) * x).toString(16).padStart(2, '0')).join('');
  }
  const typeColour = t => MAP_COLOURS.types[(Number(t) - 1) % MAP_COLOURS.types.length];
  // Status maps also mark alert and watch areas with a pattern, so they can be
  // told apart without colour (greyscale print, or readers who cannot tell the
  // colours apart): alert is cross-hatched, watch has diagonal hatching and
  // stable is plain. The map draws them as SVG patterns over the status colour;
  // legend swatches use mapPatternCss.
  const MAP_PATTERNS = { alert: 'cross', watch: 'hatch' };
  const PATTERN_INK = 'rgba(0,0,0,.6)';
  function mapPatternCss(pattern, colour) {
    const line = deg => `repeating-linear-gradient(${deg}deg, ${PATTERN_INK} 0 1.5px, transparent 1.5px 4px)`;
    if (pattern === 'hatch') return `${line(45)}, ${colour}`;
    if (pattern === 'cross') return `${line(45)}, ${line(-45)}, ${colour}`;
    return colour;
  }
  // Legend of each map option: [{ colour, label }], where colour is a hex colour
  // or 'not-scored' / 'no-data' (drawn with the page's own colours), plus
  // `pattern` ('cross' or 'hatch') where the map also draws one. `opts`
  // gives the county types (explorer.json's `types`) and the data year.
  function mapLegend(metric, opts = {}) {
    const C = MAP_COLOURS, out = [], add = (colour, label, pattern) => out.push(pattern ? { colour, label, pattern } : { colour, label });
    if (metric === 'status' || metric === 'state_ytd') { add(C.alert, 'Alert (cross-hatched)', MAP_PATTERNS.alert); add(C.watch, 'Watch (hatched)', MAP_PATTERNS.watch); add(C.stable, 'Stable'); }
    else if (metric === 'risk') [0, 0.15, 0.3, 0.45, 0.6].forEach(v => add(mapRamp(v / 0.6), v === 0.6 ? '60%+' : pct(v, 0)));
    else if (metric === 'state_outlook') { [0, 0.25, 0.5, 0.75, 1].forEach(v => add(mapRamp(v), pct(v, 0))); return out; }
    else if (metric === 'similar') { add(C.higher, 'Higher than similar counties'); add(C.inline, 'In line'); add(C.lower, 'Lower'); }
    else if (metric === 'persistent') [0, 1, 2, 3, 4, 5].forEach(v => add(mapRamp(v / 5), v === 0 ? 'Never in the highest fifth' : `${v} of 5 years${v === 3 ? ' (persistent: 3+)' : ''}`));
    else if (metric === 'type') Object.entries(opts.types || {}).forEach(([t, v]) => add(typeColour(t), `Type ${t} (${v.counties}): ${v.description}`));
    else if (metric === 'overdose') { [0, 15, 30, 45, 60].forEach(v => add(mapRamp(v / 60), v === 60 ? '60+ per 100,000' : String(v))); add('no-data', 'No published count (not zero)'); return out; }
    else if (metric === 'need') { add(C.high, 'High priority'); add(C.review, 'For review'); add(C.inline, 'Not listed'); }
    else if (metric === 'unusual') { add(C.review, opts.year ? `Unusual ${opts.year} record` : 'Unusual record'); add(C.inline, 'Nothing unusual'); }
    else return out;
    add('not-scored', 'Not scored');
    return out;
  }

  // Shareable links. The address's query string keeps the explorer's choices
  // (the hash keeps the open county, state or tab): `map` is the map option,
  // `ind` the map's indicator, `list_ind`, `list_state` and `level` the county
  // list's filters and `set` the States tab's indicator set. readView keeps
  // only the keys in VIEW_KEYS whose value is one of `allowed[key]`, so an
  // edited or outdated link falls back to the defaults instead of breaking
  // the page. viewSearch writes the choices back, leaving out those equal to
  // `defaults`, and returns '' when nothing differs.
  const VIEW_KEYS = ['map', 'ind', 'list_ind', 'list_state', 'level', 'set'];
  function readView(search, allowed = {}) {
    const p = new URLSearchParams(String(search || '').replace(/^\?/, '')), out = {};
    for (const k of VIEW_KEYS) {
      const v = p.get(k);
      if (v != null && Array.isArray(allowed[k]) && allowed[k].includes(v)) out[k] = v;
    }
    return out;
  }
  function viewSearch(view = {}, defaults = {}) {
    const p = new URLSearchParams();
    for (const k of VIEW_KEYS) {
      const v = view[k] == null ? '' : String(view[k]), d = defaults[k] == null ? '' : String(defaults[k]);
      if (v !== d) p.set(k, v);
    }
    const s = p.toString();
    return s ? '?' + s : '';
  }

  // How the full-year outlook did in its backtest for chances like `p`: the band of
  // latest.json's outlook_backtest.calibration that contains p (bands cover chances above
  // `from` up to and including `to`; a band starting at 0 includes 0, as in
  // perinatal_ews.outlook.calibration_by_band). Null when the backtest has no calibration
  // table (files written before it was added) or no backtest row fell in that band.
  function outlookBand(bt, p) {
    const cal = bt && Array.isArray(bt.calibration) ? bt.calibration : null;
    if (!cal || p == null || !Number.isFinite(p)) return null;
    const b = cal.find(c => p <= c.to && (c.from <= 0 ? p >= 0 : p > c.from));
    if (!b) return null;
    const range = `${Math.round(100 * b.from)}–${Math.round(100 * b.to)}%`;
    return { ...b, range, short: `backtest: ${b.flags} of ${b.n} flagged`,
      text: `In the backtest (${bt.years[0]}–${bt.years[bt.years.length - 1]}), ${b.flags} of ${b.n} state-indicator-years given a ${range} chance were flagged in the full year (${Math.round(100 * b.observed)}%).` };
  }

  // Printed state summary. The States tab prints with this heading above it:
  // the state, what each part of the page covers (year so far, provisional;
  // county detail, final) and, when `opts.url` is given, where and when it was
  // printed, so a printout can be traced back to the same view. `title` is the
  // document title while printing, which browsers use to name a saved PDF.
  function printHeading(D, L, st, opts = {}) {
    const name = STATE_NAMES[st] || st, now = L && L.states_data && L.states_data[st], lines = [];
    if (now) lines.push(`${L.ytd_year} so far: ${L.ytd_label}, CDC provisional data retrieved ${L.updated}; provisional results are revised monthly.`);
    lines.push(`County detail: ${D.year}, CDC final data; only counties with 100,000+ residents are scored.`);
    if (opts.url) lines.push(`Printed${opts.date ? ' ' + opts.date : ''} from ${opts.url}`);
    const stamp = now ? `${L.ytd_year}-${String(L.ytd_through_month).padStart(2, '0')}` : String(D.year);
    return { heading: `State summary: ${name}`, lines, title: `perinatal-ews ${st} state summary ${stamp}` };
  }

  const api = { outlookBand, printHeading, VIEW_KEYS, readView, viewSearch, MAP_COLOURS, MAP_PATTERNS, mapPatternCss, mapRamp, typeColour, mapLegend, nextMapArea, firstMapArea, toCsv, COUNTY_CSV, countyCsv, STATE_CSV, stateLatestCsv, STATE_NAMES, COUNTIES_IN_STATE, CAVEATS, indicatorSet, lowerLabel, rateInterval, poissonInterval, indicatorInterval, isCountIndicator, formatRate, formatRange, denominatorWord, TOOLS, countyBrief, stateBrief, stateSummary, listCounties, nationalSummary, checkNumbers, findCounty, METHOD };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.EWS = api;
})(typeof window !== 'undefined' ? window : globalThis);
