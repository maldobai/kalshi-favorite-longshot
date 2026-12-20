# When Does Message Order Improve Execution Bounds?

*Evidence from Nasdaq BX, Nasdaq PSX, and Kalshi*

Mohammed Aldobai · Private working paper · December 20, 2026 · Version 4.0

[Paper](paper/favorites-and-underdogs.pdf) · [Replication](docs/replication.md) · [Methods](docs/execution.md) · [Data dictionary](docs/data.md) · [Rights](RIGHTS.md)

When a limit order joins a queue, what does the sequence of updates reveal beyond trading volume, gross removals and the final displayed size? In an anonymous first-in, first-out model, two additional statistics determine the binary first-fill bounds. The peak of cumulative cancellations less additions can force an execution. Gross removals through the last trade can rule one out.

## Main comparison

The study scores 107,824 actual orders in five stocks on seven Nasdaq BX dates in 2019. Both procedures see the same exposure and know the initial queue and submitted size. The comparison stops before a withdrawal by the selected order. The rules never see the reference identifying a fill.

| Classifier | Undecided | False positive | False negative | Conflicts within undecided |
|---|---:|---:|---:|---:|
| Totals and terminal depth | 298 | 10 | 1 | 0 |
| Minimum depth and removals through last trade | 152 | 10 | 3 | 6 |
| Both sequence statistics | 131 | 14 | 3 | 6 |

Compared with terminal depth, the full rule leaves **15.49 fewer cases open and makes 0.56 more errors per 10,000 orders**. With equal error costs, the pooled ranking switches when leaving a case open costs 3.59% of one mistake. Equal date weights and the treatment of conflicts matter. The middle row is a follow-up diagnostic.

[Results](tables/order_results.csv) · [Dates and symbols](tables/order_effects.csv) · [Exposure counts](tables/order_flow.csv) · [Initial BX design](docs/terminal-design.md)

## Checks on interpretation

- **Institutional comparison.** In 593,206 tags across nine paired dates on BX and PSX, FIFO failures are more frequent on PSX on all seven dates before its November 2019 priority change and less frequent on both later dates. The mean daily PSX-minus-BX gap changes from +7.14 to −1.57 failures per 10,000. Both venues move. The later gap remains positive conditional on trading. This follow-up reuses the original BX sample and cannot establish causality. [Design](docs/priority-test.md) · [Rates](tables/venue_rates.csv) · [Sensitivity](tables/venue_contrasts.csv)
- **Fixed clock.** Only 7,898 of 27,300 BX price observations stay visible and positive for the full minute. Four see a trade against a subsequent arrival. An additional check stops at the first depletion. The displacement label differs from an actual order's execution.
- **Kalshi.** For 168 football underdog bids, at-price volume implies 146.12 contracts of optimistic credit. Gross removals and ordered flow give the same 0–2 range. For 92 Bitcoin underdog bids, keeping the same histories up to depletion changes 8–85 to 32–83 with order. These are conditional quantities for an absent bid. There are no actual Kalshi order acknowledgments or fill labels in the sample. [Matched comparisons](tables/path_increment.csv) · [Timing audit](tables/bitcoin_timing.csv)
- **Original motivation.** Both favorite and underdog portfolios lose after modeled fees in all four pooled families. No strategy passes the 1,970-comparison screen. [Series](tables/series.csv) · [Fee scenarios](tables/frictions.csv) · [Exploratory NBA result](tables/selection.csv) · [Separate prospective design](docs/prospective.md)

## Reproduce

From the repository root, run the first command with Python alone. The other commands use the [pinned environment](requirements.txt), a C++17 compiler with zlib for the native reader tests, and Tectonic for the paper.

```sh
python3 -m study.check
make demo
make verify
make paper
```

The [standalone equity replay](docs/replication.md#independent-equity-replay) rebuilds the main study directly from 18 exchange sample archives and five LOBSTER ZIPs. It needs no Kalshi files. The [full replay](docs/replication.md#full-offline-replay) also requires separately authorized histories. The original PDF and source filenames are retained for existing links.

This is private review material. Research, referee access and distribution permissions remain to be confirmed. No raw histories, individual order records, credentials, collection clients or trading connections are included.
