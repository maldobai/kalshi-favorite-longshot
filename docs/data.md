# Data dictionary and provenance

## Study universe

The snapshot was assembled on December 19, 2026 UTC. For sports and weather, include eligible dates from July 1, 2025 through December 17, 2026. For crypto and equity-index contracts, start on October 22, 2026. The start of each actual series can be later. See [series.csv](../tables/series.csv). Do not extrapolate to categories absent from this study.

| Family | Decision | Unit | Selection |
|---|---|---|---|
| Sports | 30 minutes before the listed start | Game | First team ticker in alphabetical order, two complementary binary settlements, one historical milestone |
| Crypto | 5 minutes after open | 15-minute window and asset | Exactly one binary listing, full 900-second session |
| Temperature | 10 a.m. local on the target date | City-day bracket | Each available binary range or tail |
| Equity | 1 p.m. New York time | Contract on the 4 p.m. close | S&P 500 or Nasdaq-100 range or threshold |

The first two sports sensitivity clocks are five minutes before and 45 minutes after the listed start. The latter does not confirm that a game is in progress. Crypto also uses minute ten. Quote times are UTC Unix seconds. The station clock comes from the local IANA time zone. The interval must be open at the observation and next-minute quote. No synthetic initial candle or stale-price substitution is used.

A valid book has positive, ordered bid and ask below a dollar. The YES midpoint defines the favorite when above 50¢. Below 50¢ the favorite is NO. Exact midpoint ties are excluded. An underdog denotes a side of one binary claim. A low-priced temperature bracket is different from an underdog team.

## Aggregate files included

| File in [tables](../tables/) | Meaning |
|---|---|
| study.json | Counts for the search and its private-ledger checksum |
| coverage.csv | Eligible contracts, missing/invalid quotes, ties, subsequent entry failures, matched pairs |
| weekly.csv | Within-family sequence of observed Monday-based UTC weeks, counts, wins, aggregate asks and fees. Amounts ending in `_units` are in ten-thousandths of a dollar. Each row aggregates at least 48 observations. |
| families.csv | Full and later aggregate strategy results by time and side, costs and marginal intervals |
| series.csv | All 27 primary series, both sides and the final period. Dates describe quoted observations. |
| frictions.csv | Midpoint discrepancy, price movement, half-spread, fee, delayed caps and no-fee comparisons |
| intervals.csv | Supplementary percentile intervals per original signal. In this file `observed` denotes the quoted ask with modeled fees. The fixed seed 316 for the supplement differs from the published main-figure seed. |
| sports_bands.csv | Pooled sports midpoint bins and weekly intervals. The favorite bin [50,55) corresponds to the underdog interval (45,50) because ties are removed. |
| search.csv | One row per screened cell, one-sided and Holm-adjusted p-values, and failed criteria. These are correlated comparisons. |
| selection.csv | NBA and all-sports near-even comparison in the original screen |
| nba.csv | Reclassification on the original listing (leg 0) and the mirror (leg 1). `lead` is minutes to listed start. `late_mark_c` compares the subsequent five-minute midpoint with all-in cost. |
| price_check.csv | First qualifying same-side purchase within seconds [1,60) after simulated entry among the 237 NBA signals |
| passive.csv | Non-block trade-through counts, cash, order scenarios and conditional bounds. See [execution.md](execution.md). |
| robustness.csv | Alternative timing, cash sizing, spread/volume selection and one-bracket comparisons |

Fields ending in `_c` are cents. Percentages are displayed in percentage units. Unmarked cash fields use dollars. ROI always divides net cash by the applicable spend. For the one-dollar rule, position size is the greatest whole quantity affordable including the fee. Multiple units at one quoted price are hypothetical. A missing ROI with zero spend is intentional.

## Sources and private input schema

The [exchange historical feed](https://docs.kalshi.com/getting_started/historical_data) changes with its cutoff. The recorded settlement and trade cutoffs were October 21, 2026 at 00:00 UTC. Market records came from both tiers. The following layout documents the input contract for a compatible snapshot. It is not an instruction to share a snapshot or a guarantee that equivalent data remain available.

Within `STUDY_ARCHIVE`, files with a `.json.gz` extension are gzip-compressed UTF-8 JSON. Fields not used by the analysis may be omitted.

| Relative path | Required contents |
|---|---|
| inputs/cutoff.json.gz | `market_settled_ts`, `trades_created_ts` as ISO timestamps |
| inputs/{series}/recent_NNN.json.gz and archive_NNN.json.gz | Market pages with a `markets` array. The replay reads ticker, event ticker, open and close times, settlement timestamp, status, binary result, notional and settlement values, and applicable fee-waiver and price metadata. |
| inputs/{series}/events_NNN.json.gz | [Events and milestones](https://docs.kalshi.com/api-reference/events/get-events), including mutually exclusive status, fee overrides, start date, type, ID and associated event tickers. |
| inputs/{series}/series.json.gz and fees.json.gz | Series fee type and multiplier plus dated `series_fee_change_arr` records. |
| inputs/{series}/quotes/{ticker}.json.gz | Ticker, found flag, sorted requested seconds and `bars`. Each [minute candle](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks) has an `end_period_ts`, volume and the `yes_bid` and `yes_ask` closing fields. Recent dollar fields and the archive's older close representation are accepted. |
| checks/depth_tree.json and checks/sports_bbo/{ticker}.json.gz | Pinned repository tree and retained records at the required seconds. Snapshot rows contain Unix seconds, best bid and ask, first bid and ask price and size, plus a source hash. |
| checks/official_trades/{ticker}_{second}.json.gz | Matching start and ticker, plus an array of [official non-block trades](https://docs.kalshi.com/api-reference/historical/get-historical-trades). Include ID, ticker, time with UTC offset, both prices, aggressor side, size and block flag. |
| checks/nba_audit/archived_starts_{offset}.json.gz and inputs/nba_books/quotes/{ticker}.json.gz | Additional event pages for the earlier NBA check and candle files for both listings. The offset indexes groups of 30 unmatched event tickers from the saved market-page order. |
| DESIGN.md | Original design record, byte-identical to [the local study protocol](original-design.md) |

The second input directory, `STUDY_BTC_TAPE`, contains one `{ticker}-6m.json.gz` per matched rotating window. Files contain ticker, minute-six Unix time in `clock_ts` and official trades with the same fields as the sports tape. The source query covered the first 13 seconds. Only seconds [2,12) can qualify for strict execution.

The [sports depth archive](https://github.com/michael3vili/Kalshi-Sports-Market-Data/tree/aa0d311c2372e99db032e638d48e5a3b096aa64b) supplies independent one-second snapshots. The original ingestion verified source CSV bytes against each Git blob ID and retained only relevant times. Re-estimation compares stored IDs with the pinned source tree. Some vendor trade records omitted prices or size. All qualifying trades in this paper therefore come from the official tape.

## Validation and limitations

Source identifiers are deduplicated across market tiers. Duplicate settlements must agree. Every paired observation satisfies the exact complementary-profit identity. An independent Decimal calculation recomputes fees on every row. A deterministic stratified sample checks the original entry and decision quotes, official label and clock. The weather brackets and index ranges are checked for a total payout of one dollar. Threshold payouts must be monotone with the strike. Two partial Miami payouts are excluded.

The data do not record a hypothetical trader's acknowledgments, queue position or fills. Reconstructed start times may incorporate updates. Missing quotes can be related to liquidity. The sports depth, selected NBA and Bitcoin checks do not enlarge the main sample. Consult the [data rights note](../RIGHTS.md) before using or sharing market data.
