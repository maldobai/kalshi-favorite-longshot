# A separate check of the priority assumption

This addendum follows the seven 2019 BX results. It precedes any inspection of PSX order records and the two additional BX dates. It preserves the [first design](terminal-design.md) and its main sample. It is an internal record of a follow-up, without external registration.

## Choice of comparison

Nasdaq announced a switch on PSX from price setter pro rata to price/display/time on November 1, 2019. See [the earlier announcement](https://www.nasdaqtrader.com/TraderNews.aspx?id=ETA2014-54) and [the change notice](https://www.nasdaqtrader.com/TraderNews.aspx?id=ETA2019-77). A first-come calculation can exclude actual executions when size affects allocation. We expect more failures per tagged exposure on PSX before the change than after, with a smaller change on BX for the same dates. First executions with older visible shares outstanding provide a directional diagnostic. No trade or market change is attributed causally to this announcement.

Use every common complete file date in the two top-level official BX and PSX sample directories. These are 20181228, 20190130, 20190327, 20190530, 20190730, 20190830, 20191030, 20191230 and 20200130. The last two follow the change. Do not substitute other dates. Report unreadable, unreconciled or missing days. Restrict paired comparisons to dates available for both venues. Use the five original symbols, parser conventions, clock, first join and exposure termination of the first design. No data-dependent activity or eligibility thresholds. Do not pool these observations with the seven-day BX comparison. This exercise reuses the BX observations.

## Measures

The main diagnostic is the number of incorrect singleton classifications plus contradictions under the ordered rule per 10,000 tagged observations through 60 seconds. Also give definitive errors and contradictions separately, the two error directions, ambiguity and observed hits. Keep every conflict in the primary method's unresolved class. The combined failure measure charges it once instead. Report the terminal comparison and the two loss examples from the original design in the underlying cells. For the mechanism check show first hits with older displayed quantity remaining, and trades by later arrivals while an unfilled tag remains exposed. Use order IDs only for diagnostics, labels and censoring.

Show paired dates. Compare PSX minus BX within date and average the daily differences equally within each regime. Report the difference of those averages (earlier minus later), its leave-one-date-out range, pooled per-observation rates and a common stock-day comparison weighting the five symbols equally whenever both have observations. As a composition check report the failure rate conditional on at least one visible trade at that price, with its denominator. This is a selected subsample. No t test, significance threshold, parameter tuning or causal design is planned. The two post-change dates give little precision. Changes in order flow, participant mix, display eligibility and fees may affect the comparison.

## Other follow-ups

After examining the initial BX performance I added a diagnostic for consistency with anonymous split cancellations, separate upper and lower refinements, a minimum-depth plus final-trade comparator and a truncated marker check ending at first depletion. These checks are exploratory on BX. They do not filter, replace or relabel the primary test. For PSX and the extra BX days keep the same variants. No prospective NBA decisions are affected.
