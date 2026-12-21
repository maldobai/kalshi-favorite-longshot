# Reproducing the withdrawal study

The equity paper, the standalone review package and the main part of the private repository use the same code and summaries. The code reads local files. It neither connects to a trading account nor fetches market data. See [release status](../RIGHTS.md) before using or circulating any material.

## Check the included results

Use the top-level directory. The reference build used CPython 3.12.2, NumPy 1.26.4, Matplotlib 3.9.2, Tectonic 0.17.0, Apple clang 21 and zlib. Use a POSIX system with C++17, a compiler supporting 128-bit integers and the overflow built-ins, zlib headers and a C or English locale. Set `CXX` to a compiler executable if necessary. Tectonic may retrieve its standard packages on a first build.

```sh
python3.12 -S -B -m study.withdrawal_summary
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
make verify PYTHON=python
make paper PYTHON=python
```

The first command verifies the aggregate checksums and accounting, tests information nesting and recreates nine summary tables in a temporary directory. No third-party Python package is needed for it. The test suite also compiles fixtures and checks the proofs against enumeration. In the full repository, `verify` includes the archived research and separate supplement. To run only the current study's tests use `python -S -B -m unittest discover -s tests -p 'test_withdrawal.py' -v`.

The print build reads the verified estimates, recreates figure and table inputs and compiles the PDF in `paper/`. The distribution archives also include the required generated inputs. The historical filename is stable across versions. A changed vintage can require a new research interpretation even if the code compiles.

## Inputs and local layout

Use permitted copies of the original archives. The list of files and intended stocks is fixed. The 82 input files for the order study total 218,923,052,524 compressed bytes. The separate [40 quote channels](../design/quote_channels.csv) for the July validation add 7,419,051,139 bytes. The overwhelming majority of the input can be streamed or staged one file at a time. The nine BX and nine PSX paired archives are read in full. Source digests in [files.csv](../evidence/withdrawal/files.csv) are fingerprints computed during this study, not publisher attestations.

| Variable | Expected contents |
|---|---|
| `STUDY_FRESH` | Fourteen ITCH subsets and matching JSON receipts from the [original follow-up](../design/new_sessions.csv). Thirteen Nasdaq dates and one March BX date. |
| `STUDY_BX` | Nine intact `YYYYMMDD.BX_ITCH_50.gz` samples in the [paired inventory](../tables/itch_sources.csv). |
| `STUDY_PSX` | Nine intact `YYYYMMDD.PSX_ITCH_50.gz` counterparts. |
| `STUDY_TRANSFER` | Ten additional ITCH subsets and JSON receipts from the [extension inventory](../design/withdrawal_sessions.csv). Use the exact file and symbol fields. |
| `STUDY_TAQ` | Forty TAQ subsets and JSON receipts from the [July channel inventory](../design/validation_channels.csv). The `bbo` subdirectory holds the 40 separate quote subsets and receipts. A channel can have zero retained rows. |
| `STUDY_WORK` | A new, empty private workspace outside the checkout and all source folders. |

Sources include the [Nasdaq Stock Market](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/), [BX](https://emi.nasdaq.com/ITCH/Nasdaq%20BX%20ITCH/), [March BX](https://emi.nasdaq.com/ITCH/Nasdaq%20BX%20ITCH/March%2020/), [PSX](https://emi.nasdaq.com/ITCH/Nasdaq%20PSX%20ITCH/) and [NYSE TAQ Integrated Feed](https://www.nyse.com/market-data/historical/taq-integrated-feed). Links and filenames identify the research vintage. Availability and permitted use may change. Use the Nasdaq-named May 30 archive from the PSX directory for the isolated check. It differs from the PSX-named file used for that pair.

## Stage the original 14 ITCH inputs

Keep all selected streams private. They contain order references. Set the six study roots and the local directories holding the original unmodified gzip files.

```sh
export STUDY_FRESH=/private/work/original
export STUDY_BX=/private/sources/bx
export STUDY_PSX=/private/sources/psx
export STUDY_TRANSFER=/private/work/extension
export STUDY_TAQ=/private/work/july
export STUDY_WORK=/private/work/new-replay
export ORIGINAL_DIR=/private/sources/original
export EXTENSION_DIR=/private/sources/extension
export CHANNEL_DIR=/private/sources/july
export BBO_DIR=/private/sources/quotes
```

For an empty `STUDY_FRESH` and all 14 local originals, this loop checks source and selected-stream hashes as it goes.

```sh
python -B -S - <<'PY'
import csv, json, os, pathlib, subprocess, sys
root = pathlib.Path(os.environ["ORIGINAL_DIR"])
dest = pathlib.Path(os.environ["STUDY_FRESH"])
with open("evidence/withdrawal/files.csv") as f:
    for row in csv.DictReader(f):
        if row["family"] not in ("initial", "march"):
            continue
        day = row["date"]
        subprocess.run([sys.executable, "-B", "-S", "-m", "study.stage_itch",
                        "--date", day, "--source", str(root / row["archive"]),
                        "--out", str(dest)], check=True)
        receipt = json.loads((dest / (day + ".json")).read_text())
        for key in ("source_sha256", "selected_sha256"):
            if receipt[key] != row[key]:
                raise ValueError((day, key))
PY
```

For a single original file, use `python -B -S -m study.stage_itch --date 20191018 --source "$ORIGINAL_DIR/S101819-v50.txt.gz" --out "$STUDY_FRESH"`. A dash for `--source` accepts compressed bytes on stdin. Do not restage a completed date into the same destination.

## Stage the additional inputs

```sh
python -B -S -m study.withdrawal_data --format itch --archives "$EXTENSION_DIR"
python -B -S -m study.withdrawal_data --format taq --archives "$CHANNEL_DIR"
python -B -S -m study.withdrawal_quotes --archives "$BBO_DIR"
```

Append `--file` with an exact inventory filename to process just one file. The commands check byte lengths, framing, decompression and file identity. The ITCH tool rederives the additional roster from every directory record before the first order. Study filters retain native messages and native order. They preserve ITCH system markers and all trade breaks. The TAQ filter retains matching symbol candidates in the permitted column positions. The parser then resolves the column from the message type and checks each symbol's sequence.

A receipt gives the original compressed hash and the selected stream's uncompressed hash. Recompression of identical retained bytes need not reproduce the gzip container. In the full replay, the stored receipts and actual selected-stream hashes enter the regenerated file ledger and are compared to the distributed vintage. A difference needs investigation before using the results.

## Run both measurement implementations

```sh
make equities PYTHON=python
make check-events PYTHON=python JOBS=3
```

The first command reconstructs 46 venue-days, repeats the horizon experiment, checks calendar evidence, compares the book with the [separate July quotes](quote-check.md), regenerates the summaries and compares all outputs with the archive. Intermediate per-stock tables stay in a temporary directory under the working root. The archived aggregates are never overwritten. Run it in a new workspace each time.

Use `make withdrawal` to compare just the order panel, or `make quotes` for the separate quote diagnostic. Use a new workspace for each.

The second command independently parses the 23 Nasdaq Stock Market files, the separate March BX file and the four July venue-days using Python. It reconstructs the five core stocks on the ITCH files and all selected groups on TAQ. It compares 22 counts and monetary sums for five reports under each of two divisible service rules and six whole-record reports. It checks the same staged inputs through different algorithms. It omits the 18 historical pair replays and does not duplicate every ancillary diagnostic. Use `JOBS=1` to limit memory or `python -B -S -m study.withdrawal_reference --date 20210713` for a single date.

## Source to result map

| Question | Implementation | Evidence |
|---|---|---|
| Which orders and clocks? | [Decoder](../study/withdrawal_replay.cpp), [book](../study/withdrawal_book.hpp) | [Coverage](../evidence/withdrawal/stocks.csv), [endings](../evidence/withdrawal/endings.csv) |
| How are the bounds derived? | [Protected prefix](../study/withdrawal.hpp), [whole records](../study/withdrawal_individual.hpp) | [Quantities and signs](../evidence/withdrawal_summary/frontier.csv) |
| Which additional bit? | [Disclosure design](../study/withdrawal_disclosure.hpp) | [By file](../evidence/withdrawal_summary/disclosure_sessions.csv) |
| Does a range settle an economic question? | [Valuation](../study/withdrawal_score.hpp), [lookups](../study/withdrawal_budget.hpp) | [Sign counts](../evidence/withdrawal/certification.csv), [lookup policies](../evidence/withdrawal_summary/lookup.csv) |
| How do we test the results? | [Oracle](../tests/withdrawal_oracle.cpp), [fixtures](../tests/test_withdrawal.py), [Python replay](../study/withdrawal_reference.py) | [Window lengths](../evidence/validation/limits.csv), [calendar checks](../evidence/validation/calendar.csv) |
| How are tables and figures built? | [Aggregate checks](../study/withdrawal_check.py), [estimates](../study/withdrawal_summary.py), [tables](../scripts/tables.py), [figures](../scripts/figures.py) | [LaTeX manuscript](../paper/favorites-and-underdogs.tex) |

## Calendar evidence

The [calendar control](../study/withdrawal_identity.py) counts opening and closing crosses, then compares AAPL and MSFT closing crosses with historical closes in trading-date units. The reports include counts of matches, without tick extracts. For May 30, 2019, the AAPL price is independently documented in an [SEC-filed pricing supplement](https://www.sec.gov/Archives/edgar/data/1666268/000095010319007357/dp107817_fwp-ps2055msfl.htm). See the [historical MSFT table](https://ca.finance.yahoo.com/quote/MSFT/history/?filter=history&frequency=1d&interval=1d&period1=1514764800&period2=1597622400) for the second close. This file also has a separate same-day cross comparison with the PSX stream. For May 15 and 18, 2026 the references are the historical close columns for [AAPL](https://finance.yahoo.com/quote/AAPL/history/) and [MSFT](https://finance.yahoo.com/quote/MSFT/history/). Use the close in the original trading-date units, excluding later split or dividend adjustments. Historical-price sites can restate earlier prices.

The [field definitions](equity-data.md) explain the observation model and any comparisons that deliberately use different information. The research chronology is in the [main design](withdrawal-design.md), [venue extension](withdrawal-venue.md), [pre-score clarification](withdrawal-interpretation.md) and [follow-up](withdrawal-sensitivity.md).
