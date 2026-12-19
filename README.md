# Queue Priority and the Measurement of Passive Execution

*Evidence from Kalshi and a Nasdaq Order-Level Benchmark*

Mohammed Aldobai · Private working paper · December 2026 · Version 3.0

[Paper](paper/favorites-and-underdogs.pdf) · [Replication guide](docs/replication.md) · [Execution assumptions](docs/execution.md) · [Data](docs/data.md) · [Rights](RIGHTS.md)

How much volume can reach a buyer joining the back of a displayed queue? A trade at a price reveals that someone accepted it. The quantity already ahead and the order of cancellations determine how much of the trade can reach a new bid.

## Main results

In 168 NFL games, the reference underdog bid encounters trades at its price in 148 cases. Crediting up to one contract of volume per bid gives 146.12 units. The ordered allocation allows zero to two across all 168 attempts, conditional on displayed priority, complete matching and unchanged execution flow. The minimum discrepancy is 85.79 units per 100 signals. A paired weekly bootstrap gives a 95% interval of 81.12 to 90.53.

| One minute at the bid | Attempts | At-price credit | Unresolved | Ordered range |
|---|---:|---:|---:|---:|
| NFL, reference underdog | 168 | 146.12 | 0 | 0–2 |
| NFL, other listing's underdog | 168 | 142.00 | 1 | 1–2 |
| Bitcoin, underdog | 92 | 85.00 | 80 | 1–83 |

Each row uses 250 ms transit. The NFL listings reference the same games. Bitcoin is a separate one-day check. If an observed level empties, an incoming order might have had unexecuted residual demand. The main analysis allows the entire unit in such windows. The [horizon sensitivity](tables/horizon_intersection.csv) additionally imposes cumulative execution across order lifetimes. No private Kalshi fill labels are observed.

[Queue results](tables/queue_bounds.csv) · [Clock alignment](tables/feed_alignment.csv) · [Weekly evidence](tables/priority_weeks.csv)

In a separate Nasdaq test, 13,267 of 71,815 tagged orders receive a visible first-share execution. Using message order reduces ambiguous classifications from 11,680 to 7,204 while increasing exceptions from 17 to 28. The test covers five stocks on one date, with censoring at own cancellations. [Order-level benchmark](tables/tagged.csv)

## Run the checks

From the repository root, the first command uses only the Python standard library. The remaining commands use the [reference environment](requirements.txt) and Tectonic for the paper.

```sh
python3 -m study.check
make demo
make verify
make paper
```

The [Nasdaq check](docs/replication.md#reproduce-the-nasdaq-benchmark-alone) can be rerun with five public sample ZIPs without Kalshi data. The complete historical replay requires separately authorized inputs. It compares the economic records and archive identity in distinct steps.

## Scope

The [original favorite–underdog screen](tables/series.csv) remains in the appendices. All eight pooled after-fee portfolios lost. The [237-game NBA estimate](tables/selection.csv) and its 81-game late test are exploratory. No rule survived correction across 1,970 comparisons. The [NBA-v2 amendment](protocol/amendment.md) supersedes the original plan before its observation window. There are no prospective results.

The manuscript and its companion code are private review materials. Public-disclosure and data permissions are pending. The repository omits raw histories, per-order ledgers, credentials and data collectors. It places no orders.
