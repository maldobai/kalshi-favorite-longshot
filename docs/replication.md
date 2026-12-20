# Reproducing the study

There are three verification routes. The included aggregates suffice for the arithmetic, the main statistical comparisons and a complete typeset build. The equity replay uses separately obtained sample archives. The complete replay also requires the original authorized Kalshi and third-party archives. No account is needed to run the code on compatible local inputs. There is no network client for market data.

## Environment

The reference system uses CPython 3.12.2, NumPy 1.26.4, SciPy 1.13.1, Matplotlib 3.9.2, PyArrow 14.0.2, Tectonic 0.17.0. The native ITCH tests and replay also use a little-endian host with a C++17 compiler, the standard build tools and zlib headers. Use an English month-name locale and an IANA time-zone database. PyArrow is used for the full depth replay. Tectonic may download its standard TeX packages on the first build.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
make demo PYTHON=python
make verify PYTHON=python
make paper PYTHON=python
```

The demonstration uses three artificial price paths and prints the resulting queue and cash intervals. The paper build regenerates all table bodies, central estimates and vector figures. The tracked [PDF](../paper/favorites-and-underdogs.pdf) is the author review copy. Font and PDF metadata can vary by system. The text describes this specific sample. Rewriting the narrative for a new sample requires separate review.

## What can be verified from aggregates?

- `python3 -m study.check` uses only the standard library. It reconciles series-level and pooled returns, thresholds, sample counts, reported selections, missingness bounds, and passive-order arithmetic. It recalculates Holm adjustments from the stored raw p-values.
- `make verify` runs the synthetic tests and the numerical checker. It checks the 140 event-market cells, monthly totals, stock and session counts, paired losses, the PSX contrasts, protocol digests and the 12-week estimate. The tests enumerate short anonymous queue histories, exercise the native reader and challenge input chronology. It independently recomputes eight marginal return intervals, the joint comparisons on both sides, the weekly and both fortnight alignments, profit tests, calibration tests and screening decisions. Tests include deliberate changes to Austin, NBA and selection results.
- `python3 -m engine.example` runs a synthetic order example without reading any historical prices.

The 172 rows of [weekly.csv](../tables/weekly.csv) give within-family counts, wins, twice the sum of underdog midpoints, asks and fees. Integer fields ending in `_units` use 10,000 units per dollar. With UTC day index d since 1970-01-01, week w is floor((d+3)/7). The two fortnight indices are floor(w/2) and floor((w+1)/2). All bootstrap draws use the same blocks for both sides. A repeated week contributes all its amounts and its entire count each time.

Full-family seeds are the first four SHA-256 bytes of `All {Family}.{timing}.all.all`, interpreted as a big-endian unsigned integer. The original NBA late seed uses `KXNBAGAME.pre30.fav50-55.holdout`. The supplementary calculations in intervals.csv use a separate seed of 316. For 10,000 draws, sample the number of occupied blocks with replacement using NumPy default_rng and int32 indices. Recompute each ratio of totals. Use linear quantiles at 0.025 and 0.975. Small differences in floating-point library versions can affect the last digits.

For each of the 1,970 [search rows](../tables/search.csv), n is late contract count, G is occupied blocks, P is total late profit in integer units and P_b is block profit. With n_b contracts per block, the saved integer `score_ss` equals the sum of (n P_b − n_b P)². The cluster-score standard error for the mean in those units is sqrt(G × score_ss / (G−1)) / n². Compute the upper Student-t tail of (P/n)/SE with G−1 degrees of freedom. Blank score fields denote a conservative p-value of one under the sparse-data rule. Use arbitrary-precision integers when reading these sums. The package has 1,630 scored and 340 default comparisons.

The checker regenerates final decisions from the supplied component flags. It cannot reconstruct omitted raw observations, the component flags themselves, every conditional subset's bootstrap, or original data availability from aggregates. Integrity hashes detect accidental changes to the reviewed files. They cannot certify the historical feed.

## Independent equity replay

The main equity findings and the PSX comparison can be rebuilt without any Kalshi records or credentials. The input archives must be obtained separately under the applicable terms. No local paths are hard-coded. The required dates are December 28, 2018, January 30, March 27, May 30, July 30, August 30, October 30 and December 30, 2019, and January 30, 2020.

1. Get the nine `YYYYMMDD.BX_ITCH_50.gz` files from the [Nasdaq BX sample directory](https://emi.nasdaq.com/ITCH/Nasdaq%20BX%20ITCH/).
2. Obtain the nine corresponding `YYYYMMDD.PSX_ITCH_50.gz` files from the [PSX sample directory](https://emi.nasdaq.com/ITCH/Nasdaq%20PSX%20ITCH/). Use only files named for PSX. Together the 18 compressed files occupy 12,484,212,310 bytes. The reader uses one day of decoded data at a time in local scratch space. The compressed size check is strict. Compare the local SHA-256 values with [itch_sources.csv](../tables/itch_sources.csv). These are study-computed receipts, not publisher attestations.
3. From the [LOBSTER sample page](https://php.lobsterdata.com/info/DataSamples.php) obtain the five full-session level 10 files for June 21, 2012. Keep the ZIPs intact outside this repository as AAPL.zip, AMZN.zip, GOOG.zip, INTC.zip and MSFT.zip. The [development data table](../tables/tagged.csv) gives each ZIP digest.
4. Point to those directories and a fresh private work folder. The C++ program uses a little-endian host, C++17 and zlib. The Python stage needs the standard library and NumPy. The default compiler command is `c++`. Set `CXX` to a compiler executable if needed.

```sh
export STUDY_BX=/path/to/bx
export STUDY_PSX=/path/to/psx
export STUDY_LOBSTER=/path/to/zips
export STUDY_WORK=/path/to/new-equity-work
make equities PYTHON=python
```

The target compares eight tables numerically with the release. It independently reconstructs both market states and labelled exposures. Source identity is a separate check. To verify strict bytes for all eight tables including archive receipts, use the following after the target completes.

```sh
for f in "$STUDY_WORK"/equities/*.csv
do
    cmp "$f" "tables/$(basename "$f")" || exit 1
done
```

The original LOBSTER calculation can also run separately. It reproduces the earlier rule used as a comparator in the paper. It does not generate the revised BX and PSX tables.

```sh
python -m study.tagged --source "$STUDY_LOBSTER" --out /path/to/empty-output
python -m study.compare --benchmark tables/tagged.csv /path/to/empty-output/tagged.csv
python -m study.compare --benchmark tables/tagged_horizons.csv /path/to/empty-output/tagged_horizons.csv
```

### Paper to file map

| Evidence | Read from | Recreated by |
|---|---|---|
| Two histories with equal totals | Constructed example, Table 1 | [Unit tests](../tests/test_order_sequence.py) |
| Sampling, methods, paired dates, shorter exposures, Figure 1 | [Exposure flow](../tables/order_flow.csv), [method counts](../tables/order_results.csv), [paired differences](../tables/order_effects.csv) | [Native reader](../study/itch_extract.cpp), [sequence rules](../study/sequence.py), [cohort builder](../study/order_panel.py) |
| Allocation regimes, date pairs and Figure 2 | [Daily counts](../tables/venue_rates.csv), [matched contrasts](../tables/venue_contrasts.csv), [stock cells](../tables/order_cells.csv) | [Venue comparison](../study/venue.py) |
| Football and Bitcoin quantities, lifetimes and cash | [Reference bounds](../tables/queue_bounds.csv), [comparison and prefix retention](../tables/path_increment.csv) | [Price paths](../study/paths.py), [credit extrema](../study/priority.py), [aggregation](../study/queue_tables.py) |
| Historical motivation and fee sensitivities | [Prices](../tables/frictions.csv), [resting scenarios](../tables/passive.csv), [screen](../tables/search.csv) | [Quote replay](../study/replay.py), [tape scenarios](../study/limits.py), [summary](../study/summary.py) |

The [table script](../scripts/tables.py) and [figure script](../scripts/figures.py) read only released aggregates. Derived table bodies and vector graphics are regenerated before compilation. The two proofs and the two-history example appear directly in the manuscript.

## Full offline replay

Use compatible, authorized local inputs in the [source layout](data.md). Keep all roots and the private work directory outside the repository. The work directory must be new. It will contain market-level data, instrument names, order scenarios and absolute paths.

```sh
export STUDY_ARCHIVE=/path/to/main-snapshot
export STUDY_BTC_TAPE=/path/to/rotating-tape
export STUDY_QUOTES=/path/to/second-quote-snapshot
export STUDY_NFL=/path/to/football-records
export STUDY_BTC_BOOKS=/path/to/bitcoin-day-root
export STUDY_LOBSTER=/path/to/zips
export STUDY_BX=/path/to/bx
export STUDY_PSX=/path/to/psx
export STUDY_WORK=/path/to/new-private-work
make reestimate PYTHON=python
```

The economic comparison canonicalizes both private ledgers by field name and a sorted multiset of row digests. It keeps duplicate rows and all economic field values. It compares each CSV as a multiset, rounding noninteger summary fields to eight decimal places with ties to even. Integer statistics retain full precision. The inputs.json file, raw ledger bytes, aggregate file digests and equity archive hashes are checked separately from normalized results. The original snapshot calendar, identifiers and schemas are still required.

For exact archived replication on a **fresh** work directory use `make reproduce` instead. It runs the same pipeline and also compares every aggregate file byte for byte, including the source receipts. If a replay has already completed, use `python -m study.compare tables "$STUDY_WORK/tables"` for the economic comparison and `diff -rq tables "$STUDY_WORK/tables"` for strict identity. Equivalent observations serialized with different retrieval metadata can pass the former and fail the latter. Neither mode recreates a historical data entitlement.

1. The replay reconstructs 147,344 paired records across all clocks from the primary catalogue. A separate decimal pass checks source identities, opening and closing times, settlement fields, quotes and the arithmetic of each debit.
2. The depth reader reconstructs both NFL listings in file order. All 382 daily closing snapshots must agree. The path analysis rereads the relevant changes and links trades to reductions. It evaluates two transit times, seven lifetimes and both directions. The Bitcoin day uses a separate recorder. Its detailed book, tape and incident files are read directly from disk. The replay repeats the older receipt cutoff to audit the effect of late updates. See [the paired timing comparison](../tables/bitcoin_timing.csv).
3. The equity check reconstructs tagged first-share labels and minute-marker displacement. It verifies all 18 native streams plus the five LOBSTER samples. The return and stress diagnostics regenerate the original historical screen, uncertainty estimates, selection checks, calibration sensitivity and synthetic protocol simulations. The full stage hashes all participating input classes.
4. The expected counts and the private economic fingerprints are in [study.json](../tables/study.json). Input-level identities are in [inputs.json](../tables/inputs.json). An economic mismatch is a failed replication. A source-only mismatch needs a provenance explanation.

## Order of research decisions

The [initial price study](original-design.md), [historical audit](revision-design.md), [queue extensions](queue-design.md) and [2012 tagged-order design](tagged-validation.md) document the development history. The football discrepancy, Bitcoin treatments and the importance of terminal depth in the 2012 data were known before the main equity evaluation.

The [seven-day BX design](terminal-design.md) was recorded in revision f9c3b34 before inspection of those scores. It fixes the terminal benchmark, protected-size path rule, conflicts, costs, clocks and calendar summaries. The [matched-venue design](priority-test.md) was recorded in revision bbdeb1c after the seven BX results and before examination of any PSX outcomes or the two extra BX dates. Its comparison reuses the seven initial BX dates. The separate upper and lower tests, the minimum-depth plus last-trade rule, compatibility diagnostic, order-reference diagnostics and depleted marker analysis were exploratory on the original BX sample. Neither design is an external registration.

The separate [NBA protocol](prospective.md) is offline and has no empirical outcomes. Its dated parameter files are unchanged.
