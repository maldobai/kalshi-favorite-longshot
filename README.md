# When Does Displayed Price Identify Queue Priority?

*Evidence from Nasdaq Order Messages*

Mohammed Aldobai · Private working paper · December 20, 2026 · Version 5.0

[Paper](paper/favorites-and-underdogs.pdf) · [Main design](docs/price-priority-design.md) · [Replication](docs/equity-replay.md) · [Data dictionary](docs/equity-data.md) · [Release status](RIGHTS.md)

The price where the book loses shares can differ from the price at which those shares trade. The paper asks when the order of display identifies which order trades first, and which first fills can still be determined if the identities of the orders are withheld.

## Evidence

The main test uses 13 previously unused Nasdaq Stock Market dates from October 2019 to June 2026. The five primary stocks are AAPL, AMZN, GOOG, INTC and MSFT. An additional group follows 27 prespecified stock positions on the same dates. A separate March 2020 BX session and nine earlier matched BX and PSX dates address differences across trading venues.

An execution passes older displayed interest if a reference that arrived earlier remains active on the same side and displayed price. Among contested executions in the five stocks, this happens in **1.16% at the display** (23,012 of 1,984,477) and **90.38% away from the display** (47,894 of 52,990). The price class is learned at execution. In every one of the 23,012 at-display cases, the executing order first appeared between 9:30 and 9:35 Eastern, even when it traded much later.

The exploratory ranking comparison was recorded before scoring the last seven Nasdaq dates. Across both groups on those dates, the earliest display and the lowest live reference point to different orders in 13,759 contested at-display executions. The lowest reference trades in every disagreement. This does not establish a universal receipt-order rule.

[Direct counts](evidence/fresh/events.csv) · [By date](evidence/summary/daily.csv) · [Venue comparisons](evidence/summary/regimes.csv) · [Sources and clocks](evidence/fresh/sessions.csv)

## Recovering first fills

Each method sees the same exposure for 2,164,618 submitted orders in the five stocks. The exposure lasts at most 60 seconds and ends before any withdrawal by that order. The actual execution reference is withheld from the decision rules. A conflict stays open. All counts include observations with no trading.

| Rule | Open | False positive | False negative | Conflicts within open |
|---|---:|---:|---:|---:|
| Pure time priority, totals | 21,509 | 1,200 | 252 | 0 |
| Pure time priority, ordered | 14,280 | 1,522 | 407 | 101 |
| Common price flag, totals | 24,138 | 0 | 0 | 0 |
| Common price flag, ordered | 18,775 | 0 | 0 | 0 |
| Mixed priority, totals | 24,047 | 0 | 0 | 0 |
| Mixed priority, ordered | 18,590 | 0 | 0 | 0 |

For histories with a price discrepancy, both rules call a fill only if the original order could no longer fit in the remaining depth. Holding this treatment fixed, message order resolves **5,363 additional cases correctly**, or **24.78 per 10,000**, without an observed additional error. Of those 5,363 cases, 4,779 end when the order is withdrawn. The additional stocks supply 4,439,254 tags on the same dates and 11,309 additional correct calls. The study reconstructs outcomes of orders actually displayed. It cannot establish how an added order would trade or what it would earn.

[Rules and losses](evidence/summary/rules.csv) · [Omit one date, week, month or stock](evidence/summary/omissions.csv) · [Exposure endings](evidence/fresh/exposures.csv) · [Sampling checks](evidence/fresh/sampling.csv)

## Reproduce

The arithmetic check needs only the Python 3.12 standard library. The tests also use C++17 and zlib. The PDF build uses the [reference environment](requirements.txt) and Tectonic.

```sh
python3.12 -S -B -m study.summary_tables
make verify PYTHON=python3.12
make paper PYTHON=python3.12
```

For a replay from independently obtained inputs, use the [staging and verification instructions](docs/equity-replay.md) and run `make equities` and `make check-events`. The historical manuscript filename is preserved for existing links. The [mixed model](docs/mixed-service-addendum.md) preceded scoring. Separate dated records document the [opening period](docs/opening-priority.md), [reference order](docs/reference-rank.md) and [primary listing](docs/listing-check.md) investigations. These records are internal and the files are a concentrated historical sample.

## Private historical supplement

The [separate Kalshi supplement](paper/kalshi-supplement.pdf) retains the original favorite and underdog screen, cost assumptions and fee-free resting-order scenarios. All eight pooled portfolios lose after the modeled transaction fees. The historical passive scenarios lack observed order acknowledgments and fills. Their results are conditional on execution assumptions. The equity paper can be rebuilt separately.

[Historical inputs](docs/data.md) · [Execution assumptions](docs/execution.md) · [Reproduction](docs/replication.md) · [Future test design](docs/prospective.md)

Use `make supplement` for that PDF and `make reproduce` for the full offline comparison with all separately permitted source files. No original feeds, raw market histories, account information, credentials or trading clients are included.
