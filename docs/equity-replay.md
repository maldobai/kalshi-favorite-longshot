# Reproducing the displayed-priority study

The standalone analysis and the full private repository use the same paper, software, design records and aggregate results. No credentials, transaction identifiers or market feed archives ship in either bundle. No account is needed to run the software on local files. The code has no trading or market-data network client.

## Start with the included results

From the top-level directory, use CPython 3.12. The arithmetic check needs only the standard library. The tests use a C++17 compiler with zlib headers. Typesetting uses Matplotlib and Tectonic. The reference environment used CPython 3.12.2, NumPy 1.26.4, Matplotlib 3.9.2, Tectonic 0.17.0, Apple clang 21 and the system zlib. Use a little-endian build host and the C or English locale. Set CXX to a compiler executable if c++ does not refer to one. Tectonic may retrieve standard packages on its first run.

```sh
python3.12 -S -B -m study.summary_tables
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
make verify PYTHON=python
make paper PYTHON=python
```

The arithmetic pass reconciles the symbol inventory, exposure endings, direct denominators, error rates, paired decision counts, quantity weighting and the original BX and PSX tag comparisons. It recomputes the summary CSVs. The tests enumerate allocations, including cases with violations of visible time priority, and run small artificial ITCH tapes through the actual decoder. The full repository's verify target also checks the separate supplement. This checks the provided results. Missing or wrongly recorded market messages cannot be certified by an aggregate digest.

The print build recreates the tables, principal estimates, figures and paper PDF. The historical filename is retained for existing links. The manuscript is written for the release sample. Changing the inputs requires reviewing the text and the analysis plan, even if the tables compile.

## Obtain the source archives independently

Use permitted local copies. The study uses the [Nasdaq Stock Market samples](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/), the [March 2020 BX sample](https://emi.nasdaq.com/ITCH/Nasdaq%20BX%20ITCH/March%2020/), and the [BX](https://emi.nasdaq.com/ITCH/Nasdaq%20BX%20ITCH/) and [PSX](https://emi.nasdaq.com/ITCH/Nasdaq%20PSX%20ITCH/) paired sessions. The archive selection is fixed in [the design](price-priority-design.md). The paper uses the stock-day as the smallest unit of audit and the trading date as the main comparison block.

| Local root | Contents |
|---|---|
| STUDY_FRESH | Privately staged chronological ITCH subsets and receipts for all 14 [listed dates](../design/new_sessions.csv). |
| STUDY_BX | Nine intact YYYYMMDD.BX_ITCH_50.gz files in the [paired inventory](../tables/itch_sources.csv). |
| STUDY_PSX | Nine intact YYYYMMDD.PSX_ITCH_50.gz counterparts. Use only the PSX-named files. |
| STUDY_WORK | An empty, new private working directory outside the checkout and the source folders. |

The new sample inventory was read on December 20, 2026 UTC. The 14 fresh files total 126,564,082,838 compressed bytes. The other 18 total 12,484,212,310 bytes. The main ITCH archive dates are in MMDDYY order in the filenames. Study tables and staging use YYYYMMDD. The receipt records sizes and SHA-256 digests computed from the bytes used in the analysis. They do not imply that Nasdaq signed the digests.

## Stage one new session at a time

The staging tool reads an existing gzip file, preserves the original frame order, checks framing and gzip integrity, and writes a much smaller gzip containing only the planned stocks and system and break messages. It never sorts executions or reconstructs their order from timestamps. Both the compressed source and the selected, uncompressed byte stream receive digests. The latter is invariant to storage compression. A matching digest checks byte identity, not completeness of the original exchange record.

```sh
export STUDY_FRESH=/private/work/selected
export STUDY_BX=/private/sources/bx
export STUDY_PSX=/private/sources/psx
export STUDY_WORK=/private/work/new-replay
python -B -m study.stage_itch --date 20191018 --source /archives/S101819-v50.txt.gz --out "$STUDY_FRESH"
```

Repeat for each row of the new-session inventory, once per distinct date. The input can instead be a compressed stream already available to the researcher. A dash means stdin, with gzip bytes intact.

```sh
python -B -m study.stage_itch --date 20200302 --source - --out "$STUDY_FRESH" < /archives/S030220-v50-bx.txt.gz
```

Keep the staged files private. They contain order references. The filter will not overwrite a completed date. Verify the receipt for each source before relinquishing the original. For a directory of all 14 archives, this loop performs both staging and identity checks. Use an initially empty STUDY_FRESH directory instead of running the two examples first.

```sh
export ARCHIVE_DIR=/archives
python - <<'PY'
import csv, json, os, pathlib, subprocess, sys
root = pathlib.Path(os.environ["ARCHIVE_DIR"])
dest = pathlib.Path(os.environ["STUDY_FRESH"])
with open("evidence/fresh/sessions.csv") as f:
    for row in csv.DictReader(f):
        day = row["date"]
        subprocess.run([sys.executable, "-B", "-m", "study.stage_itch",
                        "--date", day, "--source", str(root / row["archive"]),
                        "--out", str(dest)], check=True)
        receipt = json.loads((dest / (day + ".json")).read_text())
        for key in ("source_sha256", "selected_sha256"):
            if receipt[key] != row[key]:
                raise ValueError((day, key))
PY
```

## Replay and compare

```sh
make equities PYTHON=python
make check-events PYTHON=python
```

The first command runs both the fresh and development experiments, writes nine tables and one manifest per experiment, rebuilds four summary tables, and compares the results with the archived files. For a single component, use make fresh or make development in a new work folder instead. The second command independently reads each fresh staged stream using Python and reconciles the listing inventory and direct counts. It compares both candidate rankings including first executions and the timestamp survival test. For a single date use `python -B -S -m study.price_reference --date 20210713`. This implementation shares the staged source. It checks the queue measurement independently of the native replay engine, not independently of the exchange.

The main rolling replay and the second scoring algorithm for sampling sensitivity also agree on the original per-second cohort by date, stock group and price flag. The latter uses one range-minimum tree per visible price spell to find the minimum of depth plus cumulative executions. Subtract the execution total up to insertion to obtain the appropriate exposure-relative minimum. Replacing executions with ordinary volume gives the mixed variant. At the terminal record compare this minimum with tag size plus cumulative executions, with a common origin for both quantities. The second implementation does not use the rolling pressure update. It does share the decoded messages and visibility boundaries.

The full-archive and staged-file digests and principal comparisons are distinct checks. The results store a record for every intended stock-day, including absences. A missing file, wrong size, malformed message, unresolved reference or broken inventory stops the relevant replay. A broken trade involving a selected stock excludes that stock-day and is recorded. A discrepancy in a comparison should be investigated before using any estimates.

## Paper to code map

| Question | Primary implementation | Evidence |
|---|---|---|
| What dates and symbols are included? | [Staging](../study/stage_itch.py), [filter](../study/itch_filter.cpp) | [Session receipts](../evidence/fresh/sessions.csv), [coverage](../evidence/fresh/symbols.csv) |
| Does an execution pass earlier displayed interest? | [Order references](../study/price_replay.cpp), [second reader](../study/price_reference.py) | [By stock](../evidence/fresh/events.csv), [queue conditions](../evidence/fresh/risk.csv) |
| Does the sampling clock matter? | [Range minima](../study/price_intervals.hpp) | [All joins and shifted grids](../evidence/fresh/sampling.csv) |
| Which first fills follow from anonymous quantities? | [Model](../study/price_model.hpp), [state enumeration](../tests/model_enumeration.cpp) | [Tag counts](../evidence/fresh/tags.csv), [rule losses](../evidence/summary/rules.csv) |
| How do censoring and pricing affect classification? | [Scoring](../study/price_scoring.hpp), [paired calculations](../study/price_measures.py) | [Exposure endings](../evidence/fresh/exposures.csv), [marks](../evidence/fresh/values.csv) |
| What survives an omission? | [Estimates](../study/summary_tables.py), [arithmetic checks](../study/price_check.py) | [Daily](../evidence/summary/daily.csv), [sensitivity](../evidence/summary/omissions.csv) |
| Does the priority setting matter? | [Archived paired design](priority-test.md) | [Matched-date comparison](../evidence/summary/regimes.csv) |
| How are paper outputs generated? | [Tables](../scripts/tables.py), [figures](../scripts/figures.py) | [Manuscript source](../paper/favorites-and-underdogs.tex) |

The main design and the [mixed model](mixed-service-addendum.md) preceded the new outcomes. The other dated records cover the [opening-period split](opening-priority.md), [numeric rank](reference-rank.md) and [listing comparison](listing-check.md). These are internal research records. Earlier evaluations provide development evidence only.

The [field definitions](equity-data.md) include the units and denominators. The complete private study retains the original pre-test records. The standalone bundle includes only the earlier Nasdaq tag and marker totals needed for the equivalence checks.
