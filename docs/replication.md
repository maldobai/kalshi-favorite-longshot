# Replication guide

The primary design compares two simulated portfolios on a shared sample. The repository has three verification levels. A successful arithmetic check cannot establish that an old order would have filled.

## 1. Check the included evidence

From the root, `python3 -m study.check` requires only the Python standard library. The checker sums counts, settlement wins, entry costs and fees in [weekly.csv](../tables/weekly.csv). It compares results with the 27 individual series, verifies the price decomposition and recalculates adjusted p-values. It also reconciles passive counts and cash, including zero-trade cases.

The example in `python3 -m engine.example` is synthetic. It intentionally has no market metadata, account access or real transaction history.

## 2. Rebuild intervals, figures and manuscript

The tested reference environment is CPython 3.12.2, NumPy 1.26.4, SciPy 1.13.1, Matplotlib 3.9.2 and Tectonic 0.17.0. The main analysis also matched under CPython 3.14.3, NumPy 2.5.1 and SciPy 1.18.0. An initial Tectonic build may retrieve standard TeX packages and fonts. No market-data download is needed to rebuild the paper.

```sh
make verify
make paper
```

The output is [the PDF](../paper/favorites-and-underdogs.pdf). The TeX table inputs and vector plots are generated from CSVs. Rebuilding the PDF on different systems can change fonts, metadata, bytes and line breaks. Compare the computed numbers and page content. Narrative text describes this vintage and is not a generic report generator.

Each of the eight full-sample confidence intervals can be reconstructed from the 172 primary family-week rows. Resample whole weeks with replacement, preserving their contract counts. Divide total net cash in a draw by the number of contracts in that draw. The interval uses the 2.5th and 97.5th percentiles of 10,000 replicates. The reproducible seed is the first four bytes of the SHA-256 digest of the scenario name interpreted as a big-endian integer. The two sides share a seed.

The full selection procedure applies a one-sided cluster-score test to the final period of each candidate and uses Holm’s adjustment across 1,970 overlapping cells. The public search table contains rounded p-values. It supports checking the adjustment, not reconstructing every price-conditioned hypothesis from scratch.

## 3. Re-estimate from an authorized local snapshot

The two input roots described in [data.md](data.md) are not bundled. An authorized user with compatible cached files can reproduce the analysis offline. Use absolute paths, and choose a new private working directory outside both the repository and the archive. No credentials are read. The command will write event-level intermediate files only to the private workspace.

```sh
export STUDY_ARCHIVE=/path/to/main-snapshot
export STUDY_BTC_TAPE=/path/to/bitcoin-tape
export STUDY_WORK=/path/to/new-private-work
make reproduce
```

The pipeline runs a fresh market-by-market replay, recomputes all screens, independently reconciles the ledger in decimal arithmetic, samples 174 source records and checks the weather and index settlement families. It then derives the public tables inside the private workspace and compares them with the bundled versions. Any data mismatch or changed universe requires investigation. The downloader, local signer and account tools are deliberately excluded.

The original study used 64,993 primary pairs and 147,344 pairs across all times. See [study.json](../tables/study.json) for the canonical private-ledger fingerprint. File bytes depend on the row order, CSV dialect and exact source vintage. Ordered aggregate tables provide a second check. The original design was recorded locally, without external preregistration. The limit experiment followed the first round of results.
