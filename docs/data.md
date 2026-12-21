# Historical archive and supplement dictionary

The [equity field definitions](equity-data.md) cover the current withdrawal paper. The version 5 priority benchmark remains under evidence/fresh, evidence/development and evidence/summary. The [prior dictionary](priority-data.md) documents those fields. This file describes the earlier tables and the event-market supplement.

## Added supplementary tables

[time_bins.csv](../evidence/supplement/time_bins.csv) compares Bitcoin lower quantities on the same valid prefixes. Total uses all trading in one interval. The ms columns preserve only the cumulative quantities at the ends of the indicated millisecond bins. Path retains every message. The admission and exposure boundaries are unchanged. [influence.csv](../evidence/supplement/influence.csv) gives the upper total in dollars and the extrema after omitting a single window. The four modes refer to earlier credit, inferior prices alone, buffered inferior prices and joint credit. Positive_drops counts the resulting totals strictly above zero.

## Prior equity exposures and accounting

The [replication guide](replication.md#independent-equity-replay) lists the three archive roots and all filenames. The main calendar is the seven 2019 BX dates. The allocation test adds the common dates in December 2018 and January 2020 and nine matched PSX dates. The five ten-level LOBSTER ZIPs are a separate 2012 development sample. These are convenience data. The feeds and calendar groups are kept distinct.

| Table | Observation and meaning |
|---|---|
| [itch_sources.csv](../tables/itch_sources.csv) | One compressed sample per date and venue. The 18 SHA-256 values describe the locally replayed archives. The study does not rely on publisher checksum sidecars. |
| [itch_replay.csv](../tables/itch_replay.csv) | One row per venue, date and stock. Whole-file day_messages and day_breaks repeat on each of the five symbols. Count them once per venue-date. The rows field counts records emitted during the regular session including the seed. Native activity counters include premarket and closing messages. A replacement increments the old deletion and new addition counters. |
| [order_flow.csv](../tables/order_flow.csv) | One stock, date and sampling design. Scheduled is the pre-audit count. Missing quotes, bad joins and mutually exclusive stop reasons exhaust scheduled. For tags, tag_hit, cancel_unfilled and other_unfilled sum to the retained count. Cancel_after_hit is a subset of tag_hit. |
| [order_cells.csv](../tables/order_cells.csv) | Grouped counts by feed, date, symbol, tag or grid, seconds and segment. A missing optional segment within a stock means zero qualifying cases. |
| [order_results.csv](../tables/order_results.csv) | The same counts summed over dates and symbols within each feed, design, lifetime and segment. |
| [order_effects.csv](../tables/order_effects.csv) | Primary BX contrasts for tags and persistent markers, pooled, by date, by symbol and omitting each date in turn. The cost crossover is blank when the reduction in open cases is zero or negative. |
| [venue_rates.csv](../tables/venue_rates.csv) | One row per venue and date plus four pooled venue-period rows. Failures equal definitive errors plus conflicts. The conditional rate uses trades at that price, including those that never reached the tag. |
| [venue_contrasts.csv](../tables/venue_contrasts.csv) | Equal-date and equal-stock checks and a conditional-on-trading comparison. Each includes all nine paired dates and nine deletions. The main gap is PSX less BX. Difference is earlier gap less later gap, using unrounded rates per 10,000. |

In order tables, BX denotes the original seven 2019 dates, BX_extra denotes the two additional dates, and PSX_pre and PSX_post split at November 1, 2019. LOBSTER denotes June 21, 2012. For a tag, all means every scored join at the specified cutoff. Positive and empty partition 60-second outcomes by terminal depth. Uncensored is the positive subset that reaches 60 seconds. For the grid only, all denotes continuously visible, positive, full-minute spells under the original plan. Empty is a separate truncated follow-up through first depletion. Calendar minutes lost to the ten-level boundary appear only in the flow counts. Durations, methods and subgroups overlap.

### Reading the classifiers

A hit is an observed first execution for a tag or an execution against a later join for a grid marker. Touch is any visible execution at that price during exposure. End_forces counts final depth below the positive tag size. End_violation counts such cases without a hit. The [rule definitions](execution.md) distinguish gross removals from trading at the price.

Each method records unresolved outcomes, errors, false positives, false negatives and conflicts. A conflict counts once within unresolved. Totals uses the trade-only lower. Empty adds a depleted level for a positive tag. Terminal adds the tag-size restriction at termination. Minimum applies that restriction to the smallest recorded depth. Legacy uses the former unprotected prefix condition with the ordered upper. Intersection adds the terminal condition to legacy. Lower_only and upper_only replace one endpoint of terminal. Min_last combines minimum with the ordered upper. Path applies both ordered endpoints. New_lower and new_upper give the two kinds of decisions newly made relative to terminal. Reopened subtracts conflicts that previously had a single answer. Lower_wrong and upper_wrong identify the errors among the new decisions.

Incompatible counts failures of the split-cancellation feasibility recursion. Older_at_first counts hits when earlier displayed stock was still present. Later_before_tag counts an execution of a subsequent order while an unfilled tag was still exposed. These are ex post diagnostics that never change the score. Loss_delta fields use units of errors per 10,000. Improvement_pp and errors_pp are percentage points. The penalized case treats a conflict as one error instead of an undecided outcome.

The native reader follows the [BX](https://www.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/BXTVITCHSpecification.pdf) and [PSX](https://www.nasdaqtrader.com/content/technicalsupport/specifications/dataproducts/PSXTVITCHSpecification.pdf) ITCH 5.0 formats. It reads the directory, seeds the book, applies displayed A/F, E/C, X, D and U events, and processes trading actions. Separate P prints do not debit a visible order. Cross and interruption messages terminate the observed spell. Within a symbol, original order breaks clock ties. Time uses the running maximum of exchange timestamps, with zero clock regressions in the 90 native symbol-days. Processing a U as a retirement and new arrival can create an instantaneous empty level between the two steps. This is the stated reference convention. All output is aggregated. Private intermediates contain order identifiers.

## Original return screen

The primary return snapshot was assembled on December 19, 2026 UTC. For sports and weather, include eligible dates from July 1, 2025 through December 17, 2026. For crypto and equity-index contracts, start on October 22, 2026. The start of each actual series can be later. See [series.csv](../tables/series.csv). Do not extrapolate to categories absent from this study.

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

Within `STUDY_ARCHIVE`, files with a `.json.gz` extension are gzip-compressed UTF-8 JSON. A different serialization changes the source receipts even if the economic inputs are identical.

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

The Bitcoin input directory, `STUDY_BTC_TAPE`, contains one `{ticker}-6m.json.gz` per matched rotating window. Files contain ticker, minute-six Unix time in `clock_ts` and official trades with the same fields as the sports tape. The source query covered the first 13 seconds. Only seconds [2,12) can qualify for strict execution.

The [sports depth archive](https://github.com/michael3vili/Kalshi-Sports-Market-Data/tree/aa0d311c2372e99db032e638d48e5a3b096aa64b) supplies independent one-second snapshots. The original ingestion verified source CSV bytes against each Git blob ID and retained only relevant times. Re-estimation compares stored IDs with the pinned source tree. Some vendor trade records omitted prices or size. All qualifying trades in this paper therefore come from the official tape.

## Validation and limitations

Source identifiers are deduplicated across market tiers. Duplicate settlements must agree. Every paired observation satisfies the exact complementary-profit identity. An independent Decimal calculation recomputes fees on every row. An independent second pass checks original entry and decision quotes, official label, contract identity and times on all 147,344 paired rows. The weather brackets and index ranges are checked for a total payout of one dollar. Threshold payouts must be monotone with the strike. Two partial Miami payouts are excluded.

The data do not record a hypothetical trader's acknowledgments, queue position or fills. Reconstructed start times may incorporate updates. Missing quotes can be related to liquidity. The independent depth probes, selected NBA and Bitcoin checks do not add observations to the paired return sample. Consult the [data rights note](../RIGHTS.md) before using or sharing market data.

## Revision inputs and coverage

The main collector used a one-minute interval with no synthetic opening bar. For archived markets it requested the historical ticker endpoint from the first needed minute to the last. The recent endpoint used the batch route with the same time limits across a batch, at most 45 tickers and a conservative 7,200 potential observations. The stored record retains only the requested decision, entry and two-minute check at each clock. Missing endpoints are never carried forward. Source classes below use files read by this analysis only.

| Root | Relative layout and contents |
|---|---|
| STUDY_QUOTES | One file per available supplementary series and ticker, in the form {series}/{ticker}.json.gz. The data object holds ticker and candlesticks in the same price format. In this vintage, the second snapshot supplies NBA, MLB and NFL records. |
| STUDY_NFL | The directory kac_l2/{YYYY-MM-DD}/{ticker}.parquet contains [KacData daily files](https://kacdata.com/docs/schemas/l2). Fields include market_ticker, timestamp, local_timestamp in microseconds, event_type, yes_prices, yes_sizes, no_prices, no_sizes, delta_price, delta_size and delta_side. Ladder prices, sizes and deltas have four decimal places. |
| STUDY_NFL | Directories tape and tape15 contain {ticker}.json.gz with start, ticker, endpoint and trades. The original intervals start 60 seconds after the 60- and 15-minute decisions respectively. Both cover 300 seconds. |
| STUDY_NFL | quotes_oct25.parquet is the October 25, 2026 [Kalshi Eye NFL best-bid-and-ask sample](https://kalshieye.com/data/kalshi/kxnflgame/). Columns are ticker, UTC ts_recv in nanoseconds, yes_bid, yes_ask, yes_bid_size and yes_ask_size. The replay preserves receive order at ties and excludes later quotes. The strict comparison checks the archive digest. |

Market, event and fee pages were taken from stored exchange responses. Market tiers are deduplicated by ticker, the original candle route follows the saved settlement cutoff, and the one-minute sports tape route follows the stored trade cutoff. The historical sports collector requested 1,000 non-block trades per page and followed its cursor to exhaustion. Some older historical files lack a route tag. No source supplies an independent certificate of completeness. Explicit unfinished pagination, a missing required file or a duplicate trade ID fails the tape checks. The second quote cache is a pre-existing supplementary collection with nonrandom coverage.

The [source receipts](../tables/inputs.json) give the number of consumed files and one SHA-256 fingerprint for each class. Hash the uncompressed JSON bytes for .json.gz files. For the equity ZIPs, compressed ITCH .gz files and other binary inputs, use their original file bytes. Sort the lowercase hexadecimal digests, concatenate without separators and hash the ASCII result, retaining repeated digests for distinct paths. Even a one-file class uses this second hash. The private work folder holds the path-level manifest. These checksums establish byte identity with a saved vintage. They do not guarantee future access from an API, original completeness, or authorization to redistribute the source.

## Additional aggregate evidence

| File | Unit and interpretation |
|---|---|
| paired.csv | Joint point estimates, confidence intervals and leave-one-block-out extrema across four blocking choices. Late means the original within-series split. Common late begins October 22 UTC only for groups with earlier data. |
| chronology.csv | Earlier and later counts, cross-series overlap, common boundary purge, zero decision volume and direction changes |
| thresholds.csv, weighting.csv | Hit rates for cash equality, return equality and break-even, plus exposure and leave-one-series-out sensitivity. The equal-group rows give equal payout weight to each group, then divide weighted total cash by weighted spend. |
| calibration.csv | Ten two-sided sports residual tests and their separate Holm adjustment |
| sports_funnel.csv, clock_check.csv | Pre-settlement fixture construction and timestamp diagnostics. A milestone update can concern any field. The MLB cross-check interprets a four-digit clock in the event code in America/New_York. |
| same_time.csv, coverage_bounds.csv | Comparisons at a common decision ask and outer cash bounds for missing entries and missing decisions. Known ties abstain. A negative break-even cost means free entries would still leave a loss. |
| expanded.csv, settlement_bounds.csv | Known prices after adding recovered observations, with the settlement filter isolated. Payout-aware bounds use max(v, 1−v) for the selected listing's official YES payout v. |
| depth_selection.csv | Matched and omitted samples at each clock. The second gate requires a valid book one second after decision. The none gate drops this restriction. Effect columns compare all to matched using 10,000 common date resamples with seed 812. |
| frontier.csv | Minimum and maximum cash when a specified number of same-price orders execute, conditional on crediting every strict crossing |
| nfl_audit.json, nfl_depth.csv | Day-file checks, recorder comparison and sized ask results by transit delay |
| nfl_queue.csv, queue_bounds.csv | Earlier NFL trade-credit scenarios and the full-fallback price path calculations, respectively |

The software checks one fixed vintage. A research extension should version its own universe, access terms, sample frame and source receipts. In particular, saved exchange schedules cannot recreate contemporaneous announcements.

## Queue study inputs

The full replay reads a first and a second listing for each NFL fixture. The stored five-minute tapes have the same layout for both listings. Only the ticker-days needed for the study windows enter the inventory. Multiple files can be necessary when the lead times straddle UTC midnight. The first listing contributes 191 files and 76,625,744 messages. The second contributes 191 and 76,855,723. The same 168 games underlie each count.

Under STUDY_BTC_BOOKS provide these archived Kalshi Eye files. The filenames reflect the saved layout. No data downloader is present.

| Path | Columns or purpose |
|---|---|
| btc_discovery/terminal_queue/raw/oct25-l2.parquet | ticker, series, ts_recv, ts_venue, seq, is_snapshot, side, price, size. Snapshot rows set the ladder. Non-snapshot size changes are signed. |
| btc_discovery/sweep_bids/raw/oct25-trades.parquet | ticker, trade_id, ts_recv, ts_venue, yes_price, size, taker_side. No explicit block indicator is available in this file. |
| btc_settlement/data/incidents.parquet | UTC hour_start for the recorder outage. The four sessions opening in that hour are removed before matching. |

The [vendor's Bitcoin page](https://kalshieye.com/data/kalshi/kxbtc15m/) describes these feed types. The session roster uses the stored market catalogue and fixed UTC quarter-hours on October 25, 2026. The original 201-window rotating Bitcoin supplement excludes this day.

STUDY_LOBSTER contains the five intact sample ZIP files described in [replication.md](replication.md). The [message definitions](https://php.lobsterdata.com/info/DataStructure.php) distinguish submissions, partial cancellations, deletions, visible executions, hidden executions and trading interruptions. Message and ten-level book rows must have equal counts. Anonymous order references are used locally for stopping times, outcome verification and checks for re-use. No order IDs or raw rows are included.

## Reading the queue evidence

- [queue_bounds.csv](../tables/queue_bounds.csv) has 140 cells. Lead is minutes before the archived start for football and minutes after open for Bitcoin. Lag is milliseconds and seconds is the active lifetime. A cell counts signals separately from touches and conditional credits. The linked and unresolved groups, known rejections and skips partition the signals. A flag for any empty level can overlap another failure category. The quantity columns ending in units here are contracts. The mechanical comparison gives unknown windows the full upper endpoint. Gap per 100 is the optimistic units minus the upper endpoint, divided by attempts and multiplied by 100. The date-bootstrap diagnostics are omitted with fewer than ten dates.
- [path_increment.csv](../tables/path_increment.csv) compares all 140 cells on common support. Baseline and ordered endpoints use the same full fallback. Changed counts attempts where either endpoint tightens. Prefix_totals and prefix are the lower endpoints retaining valid earlier histories under the two rules. Pair them with baseline_high and ordered_high respectively. Retained_changed counts the union of earlier lower improvements and full-window upper improvements. The through and buffered cases use inferior-price matches separately. Joint_low combines the unbuffered through and retained-prefix lower by attempt. Cash columns pre, late, conservative and joint give minimum and maximum dollars under these four treatments. Inferior_prints counts tape messages on the specified side at inferior prices within examined depleted windows. It is not a count of trades available to the simulated bid.
- [bitcoin_timing.csv](../tables/bitcoin_timing.csv) gives 28 paired timing comparisons. The buffer columns use the original 245-second receipt read and 244-second guard. The complete columns retain every archived reduction in the 242-second exchange window even when recorded late. The input audit counts those late updates and the contracts affected. Every pair has identical selection, bid, side, initial queue and admission. The comparison changes observation validity and possible credit after placement.
- [feed_alignment.csv](../tables/feed_alignment.csv) freezes the original microsecond tape interval and checks exact trade multiplicities by exchange millisecond in each reduction window. Changes in displayed size are distinct from unmatched prints. [queue_months.csv](../tables/queue_months.csv) partitions the 250 ms, 60-second football experiment by month.
- [priority_weeks.csv](../tables/priority_weeks.csv) gives 12 nonoverlapping Monday weeks of the reference NFL comparison. Here integer volume_units, lo_units and hi_units are in ten-thousandths of a contract. [priority_audit.json](../tables/priority_audit.json) contains the paired resampling interval and replay statistics for the other listing. [horizon_intersection.csv](../tables/horizon_intersection.csv) uses the same integer scale for its original and joint endpoints.
- [bitcoin_audit.json](../tables/bitcoin_audit.json) records calendar counts and the independent minute-quote comparison. [tagged.csv](../tables/tagged.csv) contains sampled orders, exposure ending reasons, trade-only and at-price classifications, order labels, ambiguity and violations by symbol. The All row sums the five samples. [tagged_horizons.csv](../tables/tagged_horizons.csv) truncates those same histories at 1, 5, 15 and 60 seconds without reinstating orders that left observation. The 60-second columns match the legacy LOBSTER comparison and its overlap checks. Use order_results.csv for the new benchmark.
- [band_sensitivity.csv](../tables/band_sensitivity.csv) recomputes ten calibration tests for ten calendar choices. Shift is added to the baseline Monday day index before integer division by block width. [rare.json](../tables/rare.json) uses 500,000 independent Bernoulli samples at the observed midpoints with a stable date sort. Differences in ordering within dates can change simulated draws. [influence.csv](../tables/influence.csv) covers fee precision and selected-subgroup influence. [index_volume.csv](../tables/index_volume.csv) checks zero-volume observations without imputing missing fields.
- [protocol_power.csv](../tables/protocol_power.csv) contains only synthetic data. Seed 19419 generates 40,000 replicates per entry count, dependence model and expected gain. The mixture fractions and funding gates are set by the versioned protocol.
