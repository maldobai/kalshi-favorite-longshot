# Reproducing the study

This package has two input levels. The included aggregates suffice for the arithmetic, the main statistical comparisons and a complete typeset build. Historical re-estimation requires authorized records held separately. No account is needed to run the code on compatible local inputs. There is no network client for market data.

## Environment

The reference system uses CPython 3.12.2, NumPy 1.26.4, SciPy 1.13.1, Matplotlib 3.9.2, PyArrow 14.0.2, Tectonic 0.17.0. Use an English month-name locale and an IANA time-zone database. PyArrow is used for the full depth replay. Tectonic may download its standard TeX packages on the first build.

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
- `make verify` runs the synthetic tests and the numerical checker. It checks the 140 queue cells, monthly totals, the ordered Nasdaq classification counts, the protocol digests and the 12-week estimate. It independently recomputes eight marginal return intervals, the joint comparisons on both sides, the weekly and both fortnight alignments, profit tests, calibration tests and screening decisions. Tests include deliberate changes to Austin, NBA and selection results.
- `python3 -m engine.example` runs a synthetic order example without reading any historical prices.

The 172 rows of [weekly.csv](../tables/weekly.csv) give within-family counts, wins, twice the sum of underdog midpoints, asks and fees. Integer fields ending in `_units` use 10,000 units per dollar. With UTC day index d since 1970-01-01, week w is floor((d+3)/7). The two fortnight indices are floor(w/2) and floor((w+1)/2). All bootstrap draws use the same blocks for both sides. A repeated week contributes all its amounts and its entire count each time.

Full-family seeds are the first four SHA-256 bytes of `All {Family}.{timing}.all.all`, interpreted as a big-endian unsigned integer. The original NBA late seed uses `KXNBAGAME.pre30.fav50-55.holdout`. The supplementary calculations in intervals.csv use a separate seed of 316. For 10,000 draws, sample the number of occupied blocks with replacement using NumPy default_rng and int32 indices. Recompute each ratio of totals. Use linear quantiles at 0.025 and 0.975. Small differences in floating-point library versions can affect the last digits.

For each of the 1,970 [search rows](../tables/search.csv), n is late contract count, G is occupied blocks, P is total late profit in integer units and P_b is block profit. With n_b contracts per block, the saved integer `score_ss` equals the sum of (n P_b − n_b P)². The cluster-score standard error for the mean in those units is sqrt(G × score_ss / (G−1)) / n². Compute the upper Student-t tail of (P/n)/SE with G−1 degrees of freedom. Blank score fields denote a conservative p-value of one under the sparse-data rule. Use arbitrary-precision integers when reading these sums. The package has 1,630 scored and 340 default comparisons.

The checker regenerates final decisions from the supplied component flags. It cannot reconstruct omitted raw observations, the component flags themselves, every conditional subset's bootstrap, or original data availability from aggregates. Integrity hashes detect accidental changes to the reviewed files. They cannot certify the historical feed.

## Reproduce the Nasdaq benchmark alone

Use the five publicly offered **level 10** full-session ZIPs on the [LOBSTER sample page](https://php.lobsterdata.com/info/DataSamples.php) for June 21, 2012. Keep them intact outside this repository and name them AAPL.zip, AMZN.zip, GOOG.zip, INTC.zip and MSFT.zip. Only NumPy and the standard library are needed for this command.

```sh
python -m study.tagged --source /path/to/zips --out /path/to/empty-output
python -m study.compare --benchmark tables/tagged.csv /path/to/empty-output/tagged.csv
python -m study.compare --benchmark tables/tagged_horizons.csv /path/to/empty-output/tagged_horizons.csv
```

The included table gives per-symbol ZIP hashes, which can change if a vendor recompresses a file. The benchmark comparison checks the numerical results separately. The pinned sample contains 2,110,860 messages and 71,815 sampled submissions. All data are read directly from the ZIPs. The program writes aggregate counts only. See [the validation design](tagged-validation.md) for timing and censoring.

## Full offline replay

Use compatible, authorized local inputs in the [source layout](data.md). Keep all roots and the private work directory outside the repository. The work directory must be new. It will contain market-level data, instrument names, order scenarios and absolute paths.

```sh
export STUDY_ARCHIVE=/path/to/main-snapshot
export STUDY_BTC_TAPE=/path/to/rotating-tape
export STUDY_QUOTES=/path/to/second-quote-snapshot
export STUDY_NFL=/path/to/football-records
export STUDY_BTC_BOOKS=/path/to/bitcoin-day-root
export STUDY_LOBSTER=/path/to/zips
export STUDY_WORK=/path/to/new-private-work
make reestimate PYTHON=python
```

The economic comparison canonicalizes both private ledgers by field name and a sorted multiset of row digests. It keeps duplicate rows and all economic field values. It compares each CSV as a multiset, rounding noninteger summary fields to eight decimal places with ties to even. Integer statistics retain full precision. The inputs.json file, raw ledger bytes, aggregate file digests and per-ZIP hashes are checked separately from normalized results. The original snapshot calendar, identifiers and schemas are still required.

For exact archived replication on a **fresh** work directory use `make reproduce` instead. It runs the same pipeline and also compares every aggregate file byte for byte, including the source receipts. If a replay has already completed, use `python -m study.compare tables "$STUDY_WORK/tables"` for the economic comparison and `diff -rq tables "$STUDY_WORK/tables"` for strict identity. Equivalent observations serialized with different retrieval metadata can pass the former and fail the latter. Neither mode recreates a historical data entitlement.

1. The replay reconstructs 147,344 paired records across all clocks from the primary catalogue. A separate decimal pass checks source identities, opening and closing times, settlement fields, quotes and the arithmetic of each debit.
2. The depth reader reconstructs both NFL listings in file order. All 382 daily closing snapshots must agree. The path analysis rereads the relevant changes and links trades to reductions. It evaluates two transit times, seven lifetimes and both directions. The Bitcoin day uses a separate recorder. Its detailed book, tape and incident files are read directly from disk.
3. The Nasdaq check reconstructs tagged first-share labels. The return and stress diagnostics regenerate the original historical screen, uncertainty estimates, selection checks, calibration sensitivity and synthetic protocol simulations. The full stage hashes all participating input classes.
4. The expected counts and the private economic fingerprints are in [study.json](../tables/study.json). Input-level identities are in [inputs.json](../tables/inputs.json). An economic mismatch is a failed replication. A source-only mismatch needs a provenance explanation.

## Order of research decisions

The [first return design](original-design.md), [retrospective review](revision-design.md), [queue extensions](queue-design.md) and [Nasdaq validation](tagged-validation.md) cover different questions. The NFL one-minute finding predated the expanded comparison. The mirror listings reuse games. The cross-horizon restriction, shorter Nasdaq cutoffs and the classification-loss calculation were added after inspecting the per-horizon and benchmark results. All these exercises are retrospective. The [separate future plan](prospective.md) has no empirical results.
