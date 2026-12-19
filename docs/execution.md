# Measuring queue priority

The paper studies an additional bid for one contract behind displayed size at an existing price. The marker does not change the observed book. All evidence concerns a fixed recorded path. It cannot prove an order was admitted, would receive a particular priority, or would leave future orders unchanged.

## Signal and admission

1. Select the side at the first clock using the received book. In football the two archival leads are 15 and 60 minutes before the final recorded game start. In the Bitcoin full-depth exercise the clock is minute five of the 15-minute contract.
2. Sixty seconds later, choose the best bid on the original side using only messages received by then. A NO price is expressed in NO dollars. Do not relabel the side if prices change.
3. For admission after 250 ms or one second, adjust the recorded depth to the exchange cutoff. Submitting remains a receipt-time decision. Post-only crossings receive zero. The price level can disappear during transit, in which case priority is unknown.
4. Test 1, 5, 15, 30, 60, 120 and 240 seconds of activity, assuming equal outbound delay on submission and cancellation. The entry book includes the arrival millisecond. The active tape and reductions exclude both boundary milliseconds. Prices and quantities use integer ten-thousandths internally.
5. A trade at the proposed price must be initiated against the resting side. Require a distinct negative change at the same price, side, quantity and exchange millisecond. Use each change at most once. Preserve physical file order. Repeated keys create a range over matching assignments. No private order ID joins these feeds.

The previously reported continuous-time tape window is retained as a separate diagnostic in feed_alignment.csv. The coarse, earlier print scenarios in nfl_queue.csv use the original strict microsecond windows, and do not determine the ordered results. KacData timestamps are recorded on two clocks. The Kalshi Eye Bitcoin files store exchange milliseconds with small serialization noise. Reject offsets over one microsecond from the nearest millisecond. The Bitcoin trade file has no block flag. Missing coverage is never silently treated as an empty tape.

## Two endpoints on one price path

Q is initial size ahead. B is the displayed level after each message, R is gross reductions and A is matched trading. The following calculations assume complete displayed price–time priority, ordinary trade reductions, unaltered historical events and no additional executable residual. Additions join behind. Hidden and induced order flow are outside this model.

- The touch convention credits up to one unit of observed trading at the price. Ignoring all cancellations ahead instead credits the excess over Q, capped at one unit.
- The coarse upper endpoint is min(1, A, max(0, R − Q)). It pertains only to reallocating recorded executions. If all prior reductions are allowed to act before the first print it can give too much credit.
- For the ordered upper endpoint, let cancellations remove priority ahead first. A trade is credited only for the portion of its decrement beyond the initial queue after preceding reductions. Assign indistinguishable executions to the latest feasible matching decrements.
- For the lower endpoint, allow cancellations behind first. Remaining quantity ahead cannot exceed the current level. A trade consumes quantity ahead before any residual receives credit. Assign identical execution labels as early as possible.
- If the price empties, an unobserved sell remainder could have filled a new bid. For example, a two-unit immediate-or-cancel sell consumes a one-unit book and the rest disappears. A second bid could then receive the other unit even though A = R = Q = 1. The main interval is [0,1] in such cases, as it is for through-trades, tracking resets, invalid paths, missing initial levels and unmatched prints. An order known to be rejected stays at [0,0].

The main table evaluates each lifetime separately. A retrospective sensitivity imposes a common fill path across lifetimes. For each attempt it takes the running maximum of earlier lower endpoints and the reverse running minimum of later upper endpoints. A contradiction stops the comparison. It never assigns an outcome to a missing market.

## Economic and statistical calculations

At each admissible hundredth quantity, round the combined debit up and proceeds down at modeled balance precision. Take the minimum and maximum net cash under the price and settlement on that order. The football maker charge uses 175 basis points times p(1−p), and the Bitcoin sensitivity uses zero maker charge. The reported endpoints permit uncertainty about which orders receive quantity. They cannot establish realized profit.

For the main discrepancy sum touch units less the upper endpoint, divide by all attempts, and multiply by 100. Compute paired 95% percentile intervals by resampling submission dates or Monday weeks with replacement, keeping both measures together, using seed 1771 and 10,000 draws. The two listings are comparisons on the same games. Never add signals across listings, clock variants, transit assumptions or lifetimes as though they were independent.

## Checking against observed orders

The [tagged benchmark](tagged-validation.md) uses the first share of an actual submission that joins an existing best price. The original queue is the prior displayed size. The submitted order is a new addition to the observed book. Compare its visible first execution with volume and removal paths until the earliest stopping condition. With an order label, a terminal visible execution can be counted at the moment of depletion. The calculations do not impute an unobserved residual after the queue disappears.

A lower miss means a forced classification without an observed execution. An upper miss means a real execution outside the possible set. A separate follow-up truncates the original observations before 1, 5 and 15 seconds. Active order selection is unchanged. The loss comparison assigns cost one to a definite mistake and c to ambiguity. It uses no estimated cash loss for errors. The break-even fraction divides additional errors by ambiguities resolved. See [tagged.csv](../tables/tagged.csv) for the complete counts.

## Earlier price and trade-tape comparisons

A limit is a maximum purchase price. If it crosses the current ask, the executable portion takes liquidity. A post-only instruction prevents immediate execution. Whether a later resting fill pays a maker fee depends on the market. See [limit orders](https://help.kalshi.com/en/articles/13823811-limit-orders), the [fee formula](https://kalshi.com/docs/kalshi-fee-schedule.pdf), and [balance rounding](https://docs.kalshi.com/getting_started/fee_rounding).

### Four separate questions

| Question | Test |
|---|---|
| What portion of the loss is due to fees? | Remove the modeled charge without moving the entry ask or changing which signals trade. |
| How valuable would a better price be? | Give every signal the contemporaneous bid for free. This deliberately optimistic calculation assumes away execution risk. |
| What if I refuse to pay more than the original bid? | One minute later, buy only if the then-current ask is no higher than that cap. Charge taker fees. |
| What if I leave a bid resting? | Check admission where possible and use opposite-direction non-block prints. Report crossings, touches, idle signals and rejected attempts. |

The one-unit taker formula is 0.07 × M × p × (1 − p), where M is the multiplier. The maker formula for a fee-bearing series uses 0.0175 in place of 0.07. A 50¢ purchase at multiplier one costs 51.75¢ as a taker, 50.44¢ as a fee-bearing maker, or 50¢ as a zero-fee maker under the modeled direct-member precision. Each is a distinct order scenario. A single order can have portions with different fees.

The replay models total debit rounded upward to whole cents before July 7, 2026 and to $0.0001 thereafter. Historical precision and event overrides are model inputs. The MLB multiplier is halved during the documented discount period from August 7 to December 14, 2026, with final event overrides used after the listed start. The full 1x case is retained. At the December snapshot the NBA, NHL and men's college basketball series used maker fees. The women's college basketball and 15-minute Bitcoin series used ordinary quadratic taker fees with no modeled maker charge. Exact historical receipts are unavailable. The fee-free column isolates sensitivity.

### How a resting bid earns execution credit

For a YES bid, only a NO-initiated purchase can count. For a NO bid, only a YES-initiated purchase can count. The comparison uses the price in the unit of the proposed side. Exclude blocks, unknown flags, prints smaller than one full contract and timestamps outside the specified half-open interval. A trade strictly below the bid supersedes a same-price touch. Multiple fractional prints are not pooled. An interval with zero trades is different from an unavailable tape.

| Cohort | Approximate admission | Strict evidence interval | Limitation |
|---|---|---|---|
| Sports depth | One second after decision, if below the arrival ask | Seconds [2,60) following the signal | One-second resolution, incomplete queue data |
| NBA subgroup | Synchronous with the entry book one minute after decision | Seconds [1,60) following entry | Post-selection sample, unknown admission |
| Bitcoin supplement | Synchronous with the minute-six book, using the side chosen at minute five | Seconds [2,12) following entry | 17 dates, no matched arrival book for the full sample |

The BTC proxy requires two opposite kinds of taker trade in the first second. The last observed prices must imply a positive spread. Treating these prices as an indicative book can reject orders that would already be marketable. This is a sensitivity check. Both the 186 retained windows and the 201 primary windows are subsets of the crypto sample.

Strict profit credits only the strict set, paying the posted bid and applicable maker fee. Profit per signal includes the zero result for every idle or rejected opportunity. Conditional ROI divides by the strict set's spend. Zero executions give undefined ROI. The mean of a random 50% retention scenario is half the strict profit. The adverse half retains the worst half of strict fills, rounding the count upward. Another calculation permits any subset of touch-only orders to fill. Its bounds are conditional on every strict crossing filling and all other orders staying idle. These bounds measure uncertainty about queue allocation, not statistical sampling error.

The one-cent stress on the taker baseline increases the price and recomputes the fee where the stressed price remains below $1. At the price cap it subtracts an extra cent from profit. The resting stress simply charges an extra cent for each strict crossing. The [full calculations](../tables/passive.csv) distinguish fee effects from changed selection and [paired uncertainty](../tables/intervals.csv).

### Identification at a fixed number of fills

The [allocation table](../tables/frontier.csv) conditions on every strict crossing executing. For each number of credited touches, add either the least or the most profitable touches to strict cash. The grid rounds each decile to the nearest whole count, upward on a tie. The last field is the smallest count at which even the worst allocation remains profitable for that count and every larger count. A blank means there is no such threshold. The unrestricted subset columns in passive.csv separately allow arbitrary retention of strict orders, touches or both. All these calculations assign zero to the residual group.

NBA same-side purchases are checked only in their own 155 matched windows. For an earliest timestamp with multiple prices the first-price comparison uses the highest cost. The alternative is in price_check.csv. The 82 remaining games have no qualifying same-side print. In the one-second sample, the recorded later asks at seconds 2 through 5 and 57 through 59 provide a sparse check for price movement with no qualifying trade. These snapshots cannot establish an execution.

For Bitcoin, BTC_matched fixes the same 186 windows as BTC_proxy before applying the proxy rejection. The difference between the strict scenario and taking the ask uses every opportunity in that set. It therefore includes the payoff forgone on idle orders. The matched_take_pnl field compares only the subset credited with a crossing.
