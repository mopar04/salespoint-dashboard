/* Shared, dependency-free planning-horizon logic for the static PreBook module and Node regression test. */
(function (root) {
  const MONTHS = ['Sep','Oct','Nov','Dec','Jan','Feb','Mar','Apr','May','Jun','Jul','Aug'];
  const EQUAL_PROFILE = MONTHS.map(() => 1 / MONTHS.length);
  const SELL_IN_LEAD_MONTHS = 2;
  const ACTUAL_SOURCE = `Actual retailer × model monthly PY26 sell-through (two-month sell-in lead)`;
  const FALLBACK_SOURCE = `Even-month fallback with the same two-month sell-in lead (no mapped retailer × model monthly sell-through)`;
  function weightsFor(values) {
    const total = Array.isArray(values) ? values.reduce((sum, value) => sum + Math.max(0, Number(value) || 0), 0) : 0;
    return total > 0 ? values.map(value => Math.max(0, Number(value) || 0) / total) : null;
  }
  function modelProfile(feed, retailerIndex, modelIndex) {
    const values = feed && feed.profiles && feed.profiles[String(retailerIndex)] && feed.profiles[String(retailerIndex)][String(modelIndex)];
    const weights = weightsFor(values);
    return weights ? { weights, source: ACTUAL_SOURCE, mapped: true } : { weights: EQUAL_PROFILE.slice(), source: FALLBACK_SOURCE, mapped: false };
  }
  // The selected month is the planned sell-in month. Its baseline demand comes
  // from the equivalent prior-year sell-through month two months later:
  // April sell-in ← June sell-through.
  function demandShare(selected, weights) {
    return MONTHS.reduce((sum, sellInMonth, index) => {
      const sellThroughIndex = (index + SELL_IN_LEAD_MONTHS) % MONTHS.length;
      return sum + (selected && selected[sellInMonth] ? (weights[sellThroughIndex] || 0) : 0);
    }, 0);
  }
  function scaleAnnualBaseline(annualBaseline, shareByModel) {
    const scaled = {};
    Object.keys(annualBaseline).forEach(key => {
      const share = typeof shareByModel === 'function' ? shareByModel(key) : shareByModel;
      const qty = Math.round((annualBaseline[key] || 0) * Math.max(0, Number(share) || 0));
      if (qty > 0) scaled[key] = qty;
    });
    return scaled;
  }
  function profileSummary(feed, retailerIndex, annualBaseline, selected) {
    let annualUnits = 0, selectedUnits = 0, mappedModels = 0, fallbackModels = 0;
    Object.keys(annualBaseline).forEach(modelIndex => {
      const qty = Number(annualBaseline[modelIndex]) || 0;
      if (qty <= 0) return;
      const profile = modelProfile(feed, retailerIndex, modelIndex);
      const share = demandShare(selected, profile.weights);
      annualUnits += qty;
      selectedUnits += qty * share;
      if (profile.mapped) mappedModels++; else fallbackModels++;
    });
    const source = fallbackModels
      ? `${ACTUAL_SOURCE} for ${mappedModels} model${mappedModels === 1 ? '' : 's'}; ${FALLBACK_SOURCE} for ${fallbackModels} unmapped model${fallbackModels === 1 ? '' : 's'}`
      : `${ACTUAL_SOURCE} for all ${mappedModels} recommended model${mappedModels === 1 ? '' : 's'}`;
    return { share: annualUnits ? selectedUnits / annualUnits : 0, source, mappedModels, fallbackModels, annualUnits };
  }
  root.PREBOOK_SUPPLY_MONTHS = { MONTHS, SELL_IN_LEAD_MONTHS, EQUAL_PROFILE, modelProfile, demandShare, scaleAnnualBaseline, profileSummary, ACTUAL_SOURCE, FALLBACK_SOURCE };
})(typeof window !== 'undefined' ? window : globalThis);
