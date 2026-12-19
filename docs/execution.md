# What does a limit order save?

A limit is a maximum purchase price. If it crosses the current ask, the executable portion takes liquidity. A post-only instruction prevents immediate execution. Whether a later resting fill pays a maker fee depends on the market. See [limit orders](https://help.kalshi.com/en/articles/13823811-limit-orders), the [fee formula](https://kalshi.com/docs/kalshi-fee-schedule.pdf), and [balance rounding](https://docs.kalshi.com/getting_started/fee_rounding).

## Four separate questions

| Question | Test |
|---|---|
| What portion of the loss is due to fees? | Remove the modeled charge without moving the entry ask or changing which signals trade. |
| How valuable would a better price be? | Give every signal the contemporaneous bid for free. This deliberately optimistic calculation assumes away execution risk. |
| What if I refuse to pay more than the original bid? | One minute later, buy only if the then-current ask is no higher than that cap. Charge taker fees. |
| What if I leave a bid resting? | Check admission where possible and use opposite-direction non-block prints. Report crossings, touches, idle signals and rejected attempts. |

The one-unit taker formula is 0.07 × M × p × (1 − p), where M is the multiplier. The maker formula for a fee-bearing series uses 0.0175 in place of 0.07. A 50¢ purchase at multiplier one costs 51.75¢ as a taker, 50.44¢ as a fee-bearing maker, or 50¢ as a zero-fee maker under the modeled direct-member precision. Each is a distinct order scenario. A single order can have portions with different fees.

The replay models total debit rounded upward to whole cents before July 7, 2026 and to $0.0001 thereafter. Historical precision and event overrides are model inputs. The MLB multiplier is halved during the documented discount period from August 7 to December 14, 2026, with final event overrides used after the listed start. The full 1x case is retained. At the December snapshot the NBA, NHL and men's college basketball series used maker fees. The women's college basketball and 15-minute Bitcoin series used ordinary quadratic taker fees with no modeled maker charge. Exact historical receipts are unavailable. The fee-free column isolates sensitivity.

## How a resting bid earns execution credit

For a YES bid, only a NO-initiated purchase can count. For a NO bid, only a YES-initiated purchase can count. The comparison uses the price in the unit of the proposed side. Exclude blocks, unknown flags, prints smaller than one full contract and timestamps outside the specified half-open interval. A trade strictly below the bid supersedes a same-price touch. Multiple fractional prints are not pooled. An interval with zero trades is different from an unavailable tape.

| Cohort | Approximate admission | Strict evidence interval | Limitation |
|---|---|---|---|
| Sports depth | One second after decision, if below the arrival ask | Seconds [2,60) following the signal | One-second resolution, incomplete queue data |
| NBA subgroup | Synchronous with the entry book one minute after decision | Seconds [1,60) following entry | Post-selection sample, unknown admission |
| Bitcoin supplement | Synchronous with the minute-six book, using the side chosen at minute five | Seconds [2,12) following entry | 17 dates, no matched arrival book for the full sample |

The BTC proxy requires two opposite kinds of taker trade in the first second. The last observed prices must imply a positive spread. Treating these prices as an indicative book can reject orders that would already be marketable. This is a sensitivity check. Both the 186 retained windows and the 201 primary windows are subsets of the crypto sample.

Strict profit credits only the strict set, paying the posted bid and applicable maker fee. Profit per signal includes the zero result for every idle or rejected opportunity. Conditional ROI divides by the strict set's spend. Zero executions give undefined ROI. The mean of a random 50% retention scenario is half the strict profit. The adverse half retains the worst half of strict fills, rounding the count upward. Another calculation permits any subset of touch-only orders to fill. Its bounds are conditional on every strict crossing filling and all other orders staying idle. These bounds measure uncertainty about queue allocation, not statistical sampling error.

The one-cent stress on the taker baseline increases the price and recomputes the fee where the stressed price remains below $1. At the price cap it subtracts an extra cent from profit. The resting stress simply charges an extra cent for each strict crossing. The [full calculations](../tables/passive.csv) distinguish fee effects from changed selection and [paired uncertainty](../tables/intervals.csv).
