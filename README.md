# Favorites, Underdogs and Trading Costs

**Mohammed Aldobai** · Working paper · December 2026

[Read the paper](paper/favorites-and-underdogs.pdf) · [Inspect the 27 series](tables/series.csv) · [Review the limit-order test](docs/execution.md) · [Reproduce the analysis](docs/replication.md)

Sports underdogs won 32.96% of 22,111 games. Their average midpoint implied 32.17%. Paying the quoted ask and fees raised break-even to 34.54%. Can a buyer capture the difference by waiting at the bid?

## Results

Two separate portfolios take opposite sides of the same 64,993 binary contracts. The main simulation buys one unit at the next minute’s quoted ask and holds to settlement. Returns divide net profit by cumulative purchase cost including modeled fees. These are historical simulations.

| Market and decision | Contracts | Favorite | Underdog | Underdog at the same ask with fees waived |
|---|---:|---:|---:|---:|
| Sports, 30 minutes before listed start | 22,111 | −4.48% | −4.57% | +0.27% |
| Crypto, minute 5 of 15 | 26,946 | −3.13% | −4.02% | +0.07% |
| Temperature, 10 a.m. local | 11,980 | −2.33% | −14.37% | −9.24% |
| Equity indices, 1 p.m. Eastern | 3,956 | −3.23% | −14.41% | −10.25% |

The blanket underdog rule lost after fees in every series. Austin temperature favorites gained 0.12%, which disappeared under an extra cent of execution cost. The data span July 2025 to December 2026, with shorter windows for some markets. Multiple contracts can share a settlement event. [Coverage and exclusions](tables/coverage.csv) · [All aggregate returns](tables/families.csv)

**The NBA finding is exploratory.** Underdogs with a decision midpoint strictly above 45¢ and below 50¢ earned 14.38% in 237 games. That group failed correction for 1,970 comparisons. Removing every fee at the ask produced a different result from waiting for a resting order to trade. Only six proposed underdog bids had strict trade-through evidence, and another 152 had a touch only. Assigning the six bids a full execution earned $0.17 in total under modeled maker fees. Actual queue priority is unknown. [Selection results](tables/selection.csv) · [Execution scenarios](tables/passive.csv)

## Check the results without raw data

The standard-library checks require Python 3.12 or newer. Run these commands from the repository root. They make no network requests.

```sh
python3 -m study.check
python3 -m engine.example
python3 -m unittest discover -s tests -p test_engine.py
```

The first command reconstructs the primary returns from 172 family-week aggregates and checks the Holm adjustment. The example uses entirely synthetic prices. The analysis contains no account connections or order submission.

For interval replication, all tests and figure generation, use a Python 3.12 virtual environment with the tested dependencies.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
make verify PYTHON=python
make paper PYTHON=python
```

The compiled PDF and LaTeX source are included. `make paper` uses the [build scripts](scripts/) to regenerate the five figures and eight tables from the aggregate CSVs, then runs Tectonic. See the [replication guide](docs/replication.md) for the separate steps that require authorized market data.

## Repository guide

| Location | Contents |
|---|---|
| [Paper](paper/favorites-and-underdogs.tex) | Editable LaTeX manuscript |
| [Engine](engine/) | Generic integer fee arithmetic, quote conversion and passive-order evidence |
| [Study](study/) | Offline sampling, paired scoring, calendar resampling, multiplicity and execution checks |
| [Tables](tables/) | Aggregate estimates, weekly sums, sensitivity analyses and search diagnostics |
| [Tests](tests/) | Synthetic edge cases and accounting checks |
| [Design](docs/original-design.md) | Original design record for the paired study |
| [Data dictionary](docs/data.md) | Source definitions, required inputs, clocks and limitations |

## Citation and use

Aldobai, Mohammed. 2026. *Favorites, Underdogs and Trading Costs: A Paired Study of Prices and Limit Orders on Kalshi*. Working paper, version 1.0. [Citation metadata](CITATION.cff)

The author proposed the question. OpenAI Codex assisted with the implementation, numerical checks, interpretation, drafting and typesetting. This working paper has not been peer reviewed. No live trades were placed.

The original market archives, trade IDs, individual observations, credentials and account data are excluded. This draft does not confer permission to redistribute third-party data. See [rights and release status](RIGHTS.md).
