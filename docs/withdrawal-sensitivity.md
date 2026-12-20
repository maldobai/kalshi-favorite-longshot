# Additional disclosure sensitivities

The two scenarios in this note are exploratory on every file. They were chosen after computing the first information curves on the 13 development dates, January and March 2019, and the first National session. No claim of independent testing attaches to either. They do not change the primary withdrawal design, sample or economic comparison.

## Clock alignment

A data custodian might report a wall-clock second rather than seconds elapsed since submission. Compare those partitions on the same ordered observations. Both exclude all other recipient identifiers. Neither alignment is assumed to nest the other. A withdrawal with an exact matching timestamp can still share that timestamp with other removals.

## A limited number of record lookups

This is an ex post audit, after the 60-second reference midpoint is available. Use unrestricted service. Suppose an independent evaluator can request a first-withdrawal report for only some of the records that contribute nonzero uncertainty to the signed aggregate mark. A reply gives the elapsed second of the first withdrawal, or certifies that there was none through the external cutoff. No prior knowledge of these replies is available.

Use the same number of requests within each stock-day under three policies. The first prioritizes the widest contribution to the unlinked mark interval, namely absolute per-share mark times unlinked quantity width. The second prioritizes submitted notional. Break ties by original submission order. The third is uniform sampling without replacement among the same uncertain observations. Compute its exact expected interval width, rounded to the nearest half price unit per stock-day. Do not infer certification probabilities from an expected width.

Compare 0, 1, 5, 10, 25, 50 and 100 percent of the positive-width observations, rounding the number of requests upward. Include stock-days with no need for a request. Report actual budgets and strict sign decisions, with zero-valued endpoints left undecided. Compare the two deterministic policies to the best possible reduction in the sum of marginal widths if a request instead returned the full quantity. Sorting by width is optimal for that stronger information product under equal costs. No optimality claim is made for one-second reports, which can leave residual uncertainty. No broker, regulator or data provider is assumed to offer this service.

## Length of the outside window

Because the main one-second report is short relative to a minute, rerun the original five names and 13 dates at outside limits of 1, 5, 15, 60 and 300 seconds. Hold the order selection fixed, measure only quantity and first fill on each horizon, and cross-check the one-minute counts against the main release. This comparison was added after seeing the development results. When the observation lasts at most a second, a one-second elapsed bin can reveal only withdrawal status. The longer limits still stop at depletion, interruption, ten-level exit and end of session.

## When each report can hit the submitted order only in full

After inspecting the first six matched files, both National sessions and the initial panel, I added a stronger size test. It is exploratory on all files. Keep the unrestricted allocation rule for the rest of the book. Require an execution to charge the selected order either the entire reported amount or zero. Impose the same rule on nontrade reductions. A deletion or replacement must remove the entire residual. An ITCH cancel cannot exceed the residual. A size reduction at retained rank on the July feeds must leave a positive residual. Enforce these restrictions after a first reduction as well, although later executions do not count towards the outcome. Hide identifiers and the remaining balances of other orders. The model does not require the pooled rest of the book to have a feasible decomposition into individual exchange orders.

Compare no link, status, elapsed second, 100 milliseconds, 1 millisecond and exact removal index, keeping order selection, service, labels and valuation clocks fixed. Check against enumeration and against the simpler minimum-trade filter. The exact index in this experiment already reveals the size and type of that record.

## Disclosing a single additional bit

This is an exploratory design exercise, added after the first seven matched files, the initial panel and the two National sessions had been processed. The question is how to convey the most about a withdrawal if the recipient knows its status and can receive one additional bit on withdrawn orders. Use only the ordered anonymous flows, unrestricted service and divisible quantities. For every possible withdrawal record compute the pre-withdrawal execution endpoints. Compare a split at 30 seconds, a split after the first half of the feasible records rounded up, and a split minimizing the worst absolute deviation in either endpoint from observing the exact event. Choose the earliest minimizing split among nonempty halves. A constant signal suffices for a single candidate. The rule is fixed without using the realized withdrawal index, label or midpoint. The response itself uses the realized withdrawal index. Report both worst-case endpoint errors and realized quantity and mark ranges. Count the distinct pairs of endpoints and hence the minimum alphabet needed to copy both exact-event extrema. This criterion does not minimize mean interval width, identify precise timing, or provide a privacy guarantee.

## Remaining files at the time of this amendment

December 20, 2026 UTC. The experiment above is data-informed. Its original analysis used the first matched dates, National and the previous Nasdaq panel. The two May archives labeled MAY15 and MAY18 and the two NYSE main-market sessions have yet to produce any outcome for this project. Their rosters and inclusion conditions remain fixed. The National files on the same two July dates have been seen. The January 2020 Nasdaq file is in transfer. Keep that file with its original matched group.

For the core five on each May file separately, check two directional predictions. The endpoint-based bit will leave lower realized quantity width than the elapsed second. It will copy the exact event's two extrema in more than half of the withdrawn cases for which status alone fails to copy them. Conditioning on this second group avoids counting trivially certain orders as successes. Keep all other files, including NYSE, as separate diagnostics. Observed failures of either prediction belong in the results. The algorithm minimizes the largest possible endpoint error and neither prediction is a mathematical implication of that criterion. There is no prediction about the sign of valuation or trading profits. Two dates carry little calendar information.

SHA-256 identifiers of the working implementations at this point are listed below. These refer to the exact source bytes, including whitespace.

| Implementation | SHA-256 |
|---|---|
| Quantity extrema | `aa7314777d95dc15590d557d88e58a2c0a6cb9b03bc68c1bcd0fa02c5b32dfc7` |
| Binary disclosure | `6f0c2cf4747c9bb6c7060e3068a55cbdddfc1096d0784193f7a61dd765450b39` |
| Single recipient | `d5045f0f3dedb9cbd3de7541d32d336326a28976acb1bf6e1d01d2221067d116` |
