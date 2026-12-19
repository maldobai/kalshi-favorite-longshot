# Reproducing the study

This package has two input levels. The included aggregates suffice for the arithmetic, the main statistical comparisons and a complete typeset build. Historical re-estimation requires authorized records held separately. No account is needed to run the code. There is no network client for market data.

## Environment

Reference system: CPython 3.12.2, NumPy 1.26.4, SciPy 1.13.1, Matplotlib 3.9.2, PyArrow 14.0.2, Tectonic 0.17.0. Use an English month-name locale and an IANA time-zone database. PyArrow is needed only for historical depth. Tectonic may download its standard TeX packages on the first build.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
make verify PYTHON=python
make paper PYTHON=python
```

The paper build regenerates all table bodies, central estimates and vector figures. The tracked [PDF](../paper/favorites-and-underdogs.pdf) is the author review copy. Font and PDF metadata can vary by system. The text describes this specific sample. Rewriting the narrative for a new sample requires separate review.

## What can be verified from aggregates?

- `python3 -m study.check` uses only the standard library. It reconciles series-level and pooled returns, thresholds, sample counts, reported selections, missingness bounds, and passive-order arithmetic. It recalculates Holm adjustments from the stored raw p-values.
- `make verify` runs the synthetic tests and the numerical checker. It independently recomputes eight primary marginal intervals, the joint comparisons on both sides, the weekly and both fortnight alignments, profit tests, calibration tests and screening decisions. Tests include deliberate changes to Austin, NBA and selection results.
- `python3 -m engine.example` runs a synthetic order example without reading any historical prices.

The 172 rows of [weekly.csv](../tables/weekly.csv) give within-family counts, wins, twice the sum of underdog midpoints, asks and fees. Integer fields ending in `_units` use 10,000 units per dollar. With UTC day index d since 1970-01-01, week w is floor((d+3)/7). The two fortnight indices are floor(w/2) and floor((w+1)/2). All bootstrap draws use the same blocks for both sides. A repeated week contributes all its amounts and its entire count each time.

Full-family seeds are the first four SHA-256 bytes of `All {Family}.{timing}.all.all`, interpreted as a big-endian unsigned integer. The original NBA late seed uses `KXNBAGAME.pre30.fav50-55.holdout`. The supplementary calculations in intervals.csv use a separate seed of 316. For 10,000 draws, sample the number of occupied blocks with replacement using NumPy default_rng and int32 indices. Recompute each ratio of totals. Use linear quantiles at 0.025 and 0.975. Small differences in floating-point library versions can affect the last digits.

For each of the 1,970 [search rows](../tables/search.csv), n is late contract count, G is occupied blocks, P is total late profit in integer units and P_b is block profit. With n_b contracts per block, the saved integer `score_ss` equals the sum of (n P_b − n_b P)². The cluster-score standard error for the mean in those units is sqrt(G × score_ss / (G−1)) / n². Compute the upper Student-t tail of (P/n)/SE with G−1 degrees of freedom. Blank score fields denote a conservative p-value of one under the sparse-data rule. Use arbitrary-precision integers when reading these sums. The package has 1,630 scored and 340 default comparisons.

The checker regenerates final decisions from the supplied component flags. It cannot reconstruct omitted raw observations, the component flags themselves, every conditional subset's bootstrap, or original data availability from aggregates. Integrity hashes detect accidental changes to the reviewed files. They cannot certify the historical feed.

## Full offline replay

Read the [source contract](data.md) and [rights note](../RIGHTS.md) first. Choose four existing input roots and a new working directory outside this repository and all source roots. The work directory will contain sensitive local identifiers and absolute paths. Keep it private.

```sh
export STUDY_ARCHIVE=/path/to/main-snapshot
export STUDY_BTC_TAPE=/path/to/bitcoin-tape
export STUDY_QUOTES=/path/to/second-quote-snapshot
export STUDY_NFL=/path/to/football-files
export STUDY_WORK=/path/to/new-private-work
make reproduce PYTHON=python
```

1. `study.replicate` rebuilds the complete paired ledger, date splits, screens and robustness cases. A separate decimal pass checks every row against its stored source quotes, market identity, opening and closing times, settlement timestamp, payout and fee arithmetic. Weather brackets, index ranges and thresholds receive additional checks.
2. `study.level2` replays 76,625,744 messages for 168 football games. It checks each closing snapshot, writes private checkpoints, and hashes the source files. A fresh work directory forces a full replay.
3. `study.tables` rebuilds aggregate tables, including matched missingness comparisons, paired intervals, order scenarios, allocation bounds, the second recorder and source receipts. `diff -rq` compares every resulting aggregate with the repository version. A missing file or a mismatch requires investigation.

For this vintage, the expected counts are 64,993 primary pairs, 147,344 paired contract-times, 27 series, and zero surviving rules. See [study.json](../tables/study.json) for the ledger digest. The [original design](original-design.md) is preserved as written. The [revision design](revision-design.md) records retrospective checks. The [future NBA plan](../protocol/README.md) uses different dates and no historical observations. Its [scorer](prospective.md) does not participate in the retrospective replay.
