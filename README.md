# Favorites, Underdogs, and Trading Costs

**Mohammed Aldobai** · Working paper · December 19, 2026

[Manuscript](paper/favorites-and-underdogs.pdf) · [Results by series](tables/series.csv) · [Limit orders](docs/execution.md) · [Replication](docs/replication.md) · [Data and permissions](RIGHTS.md)

What does an underdog's win frequency tell a buyer who has to pay the ask? I compare one-contract purchases on both sides of the same 64,993 binary contracts. Each direction is a separate simulated portfolio. Returns divide net cash by cumulative purchase cost including modeled fees.

| Decision | Pairs | Favorite | Underdog | Underdog at the same ask without fees |
|---|---:|---:|---:|---:|
| Sports, 30 minutes before archived start | 22,111 | −4.48% | −4.57% | +0.27% |
| Crypto, minute 5 of 15 | 26,946 | −3.13% | −4.02% | +0.07% |
| Temperature, 10 a.m. local | 11,980 | −2.33% | −14.37% | −9.24% |
| Equity indices, 1 p.m. Eastern | 3,956 | −3.23% | −14.41% | −10.25% |

## Findings

- **Portfolio ranking depends on the denominator.** Sports underdogs won 32.96% of the time. They needed 32.18% to match favorite profit per unit, 32.98% to match return on spend, and 34.54% to break even. They lost 1.56 cents less per contract. The paired 95% interval for their return difference spans −2.57 to +2.38 percentage points. [Thresholds](tables/thresholds.csv) · [Paired estimates](tables/paired.csv)
- **Quote matching misses selection.** All 198 overlapping games in a depth check matched both prices at both clocks. Adding 27 omitted games moved the underdog win rate less midpoint from +1.17 to −0.72 percentage points. This finding concerns 21 dates. [Coverage audit](tables/depth_selection.csv) · [Missing-entry bounds](tables/coverage_bounds.csv)
- **A trade at a bid reveals little about a new order.** In 168 football games, opposing trades reached 148 underdog bids in the 15-minute experiment. With aligned clocks and displayed priority, at most two could receive quantity. Results vary with assumed clock alignment. [Queue scenarios](tables/nfl_queue.csv) · [Bounds](tables/queue_bounds.csv)
- **No rule passed the historical search.** Near-even NBA underdogs returned +14.38% across 237 games. The last 81 returned +21.70%, with a one-sided p-value of 0.0113 and Holm-adjusted p-value of 1.00 across 1,970 tests. The [future protocol](protocol/README.md) has no results. [Selection](tables/selection.csv) · [Search](tables/search.csv)

## Reproduction

The fast check uses the Python standard library. The full verification and paper build use the [pinned environment](requirements.txt) with Python 3.12 and Tectonic. Run from the repository root.

```sh
python3 -m study.check
make verify
make paper
```

The [guide](docs/replication.md) distinguishes aggregate verification from a complete offline replay of authorized files. [Input definitions](docs/data.md) describe the December vintage. The repository contains no source-market files, private ledgers, credentials, collection client, or order-routing code.

This private draft is for author review. Permission for research use and public disclosure is pending. The work has not been peer reviewed.
