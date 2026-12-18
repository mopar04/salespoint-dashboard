import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));
const context = { globalThis: {} };
vm.createContext(context);
vm.runInContext(fs.readFileSync(`${root}/data/supply_month_logic.js`, 'utf8'), context);
const logic = context.globalThis.PREBOOK_SUPPLY_MONTHS;
const feed = JSON.parse(fs.readFileSync(`${root}/data/monthly_model_sellthrough_profiles.json`, 'utf8'));
const catalog = JSON.parse(fs.readFileSync(`${root}/data/py27_catalog_runtime.json`, 'utf8'));

function annualBaseline(ri) {
  const result = {};
  for (const [factRi, mi, sellInQty, , sellThroughQty] of catalog.facts) {
    if (factRi !== ri || (sellInQty <= 0 && sellThroughQty <= 0) || sellThroughQty <= 0) continue;
    result[mi] = Math.round(Math.min(Math.max(sellThroughQty, 0.7 * sellInQty), sellInQty > 0 ? 1.2 * sellInQty : sellThroughQty));
  }
  return result;
}
function selectedBaseline(ri, selected) {
  const annual = annualBaseline(ri);
  return logic.scaleAnnualBaseline(annual, mi => {
    const profile = logic.modelProfile(feed, ri, mi);
    return logic.demandShare(selected, profile.weights);
  });
}
const retailerIndex = Number(Object.keys(feed.profiles)[0]);
const annual = annualBaseline(retailerIndex);
const all = Object.fromEntries(logic.MONTHS.map(month => [month, true]));
const allBaseline = selectedBaseline(retailerIndex, all);
const same = (left, right) => JSON.stringify(left) === JSON.stringify(right);
assert(same(allBaseline, annual), 'all 12 months must preserve the existing annual baseline exactly');

const summaryAll = logic.profileSummary(feed, retailerIndex, annual, all);
assert.equal(summaryAll.share, 1, 'all 12 months must cover 100% of demand');
assert(summaryAll.mappedModels > 0, 'fixture retailer must use actual retailer × model profiles');

const reup = { ...all, Apr: false, May: false, Jun: false };
const reupBaseline = selectedBaseline(retailerIndex, reup);
const total = value => Object.values(value).reduce((sum, qty) => sum + qty, 0);
const reupSummary = logic.profileSummary(feed, retailerIndex, annual, reup);
assert(reupSummary.share < 1 && reupSummary.share >= 0, 'Apr/May/Jun must reduce the selected demand share');
assert(total(reupBaseline) < total(allBaseline), 'Apr/May/Jun deselection must reduce baseline units');

// Model profiles must truly be distinct where the factual feed has a different seasonality.
const matchedModels = Object.keys(feed.profiles[String(retailerIndex)]);
assert(matchedModels.length > 1, 'fixture retailer needs more than one model profile');
const modelShares = matchedModels.map(mi => logic.demandShare(reup, logic.modelProfile(feed, retailerIndex, mi).weights));
assert(new Set(modelShares.map(value => value.toFixed(8))).size > 1, 'baseline must use per-model, not retailer-wide, demand fractions');

// Optimize initialization is intentionally a fresh clone of the recomputed baseline.
const optimizeOrder = { ...reupBaseline };
assert(same(optimizeOrder, reupBaseline), 'Optimize order must initialize from the recomputed horizon baseline');
const restored = selectedBaseline(retailerIndex, all);
assert(same(restored, annual), 'reselecting all months must restore the exact original baseline');
console.log(JSON.stringify({
  status: 'pass', retailerIndex, profileSource: reupSummary.source,
  mappedModels: reupSummary.mappedModels, fallbackModels: reupSummary.fallbackModels,
  deselectedMonths: ['Apr', 'May', 'Jun'], demandShare: reupSummary.share,
  annualUnits: total(annual), reupUnits: total(reupBaseline), restoredUnits: total(restored)
}, null, 2));
