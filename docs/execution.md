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

## Identification at a fixed number of fills

The [allocation table](../tables/frontier.csv) conditions on every strict crossing executing. For each number of credited touches, add either the least or the most profitable touches to strict cash. The grid rounds each decile to the nearest whole count, upward on a tie. The last field is the smallest count at which even the worst allocation remains profitable for that count and every larger count. A blank means there is no such threshold. The unrestricted subset columns in passive.csv separately allow arbitrary retention of strict orders, touches or both. All these calculations assign zero to the residual group.

NBA same-side purchases are checked only in their own 155 matched windows. For an earliest timestamp with multiple prices the first-price comparison uses the highest cost. The alternative is in price_check.csv. The 82 remaining games have no qualifying same-side print. In the one-second sample, the recorded later asks at seconds 2 through 5 and 57 through 59 provide a sparse check for price movement with no qualifying trade. These snapshots cannot establish an execution.

For Bitcoin, BTC_matched fixes the same 186 windows as BTC_proxy before applying the proxy rejection. The difference between the strict scenario and taking the ask uses every opportunity in that set. It therefore includes the payoff forgone on idle orders. The matched_take_pnl field compares only the subset credited with a crossing.

## Football depth and priority

The NFL sample is a separate reconstruction using every available first-team listing with daily depth in the eligible fixture catalogue. It retains the official cash value of a fractional settlement. Signal times are 60, 30 and 15 minutes before the archived milestone. The 30-minute decision is the common taker check. The other two clocks have matching five-minute trade intervals and support the queue exercise.

Read storage order within each day and use the running maximum of local receipt timestamps. Apply a full replacement on a snapshot. Add signed changes in integer ten-thousandths to the indicated bid ladder. For a deadline include all rows received by then. A day-end snapshot must agree exactly with the last reconstructed state. The quote at the best NO bid supplies the YES ask and quantity, and conversely. The age column measures time since the most recent depth message, even if it did not change the best quote.

For an ask purchase, test the entry book 60 seconds after decision and again with 250 ms, 1 s, 5 s and 30 s additional transit. Require at least one displayed unit. For a bid submission, use the best bid at the nominal entry and check admission after 250 ms or 1 s. With equal delays on submission and cancellation, the active interval lasts 60 seconds. Count opposing prints strictly inside it. Exact admission ties receive no credit. A reset invalidates priority tracking. Fractional volume is relevant in this exercise. For standalone scenario accounting, round a combined order debit up and settlement proceeds down to USD 0.0001.

Let Q be quantity ahead at arrival, A opposite-initiated volume at the limit, R the cumulative displayed decreases there, and B the volume strictly below. All quantities are in selected-side units. The [scenarios](../tables/nfl_queue.csv) use the following conventions.

| Scenario | Quantity before truncating to one contract |
|---|---|
| through | One for an individual crossing of at least one contract, otherwise zero |
| back | B + max(0, A − Q) |
| half_ahead | B + max(0, A − Q/2) with half the initial queue rounded up in storage units |
| front | B + A |
| depletion_cap | B + min(A, max(0, R − Q)) for reconciled records |

The conservative back scenario gives no cancellation credit. In the cap calculation, at most R − A can be cancellations when executions are included in reductions. Subtracting R in full and then crediting A again would count trade reductions twice. The cap assumes unchanged order flow, displayed priority, admission, compatible clocks and a complete link between executions and decreases. There are no baseline lower-price trades. These are conditional quantities, not fills.

If A exceeds R or the book resets, the cap scenario assigns zero modeled cash and the separate [outer ranges](../tables/queue_bounds.csv) allow the entire unit. The latter enumerate zero through the allowed size in hundredths and sum each order's minimum and maximum possible cash. A negative shift moves the print window earlier. Moving the print window by ±250 ms while holding the depth path fixed illustrates sensitivity to source clocks. The second recorder checks the best prices and sizes on the common date. It can check the initial queue size only. Neither source identifies order ownership, exact cancellations ahead, or hidden priority.
