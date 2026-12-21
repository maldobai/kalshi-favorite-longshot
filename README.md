# Withdrawal Uncertainty and the Identification of Passive Execution

Mohammed Aldobai · Private working paper · December 20, 2026 · Version 6.0

[Paper](paper/favorites-and-underdogs.pdf) · [Design](docs/withdrawal-design.md) · [Replication](docs/equity-replay.md) · [Data dictionary](docs/equity-data.md) · [Release status](RIGHTS.md)

A bid for three shares joins one older share. One share cancels, two shares trade and the final share cancels. Which cancellation belonged to the new bidder? The same public history is consistent with zero or two shares executed before that bidder first withdrew.

The paper derives sharp marginal execution bounds for an order already in the book and grades them against actual exchange references. It varies what a reviewer learns about the first nontrade reduction while keeping the outside clock fixed. A separate experiment requires that every debit assigned to the selected order be assigned in full. The remaining book is pooled. Intervals summed across overlapping orders can be conservative.

## Main results

The development sample contains 2,162,835 qualifying orders and 160,126,080 submitted shares in five stocks on 13 Nasdaq dates. Baseline service is unrestricted and aggregate debits are divisible.

| Withdrawal information | Width per 100 shares | First fill unresolved | Signed 60-second mark, bp |
|---|---:|---:|---:|
| No link | 37.41 | 872,348 | [−0.6428, 0.5572] |
| Status | 7.13 | 175,517 | [−0.1143, 0.0503] |
| Elapsed second | 2.41 | 72,411 | [−0.0758, 0.0037] |
| First trade before withdrawal | 1.51 | 38,919 | [−0.0604, −0.0137] |
| Exact event | 1.36 | 37,922 | [−0.0586, −0.0156] |
| Linked withdrawal size | 0.15 | 2,912 | [−0.0415, −0.0375] |

The second captures 93.9% of the reduction available between no link and linked size. On seven additional Nasdaq dates with 835,290 orders in the five stocks, the figure is 94.1%. Those dates overlap earlier work on other venues. The signed intervals are basis points of initial notional on orders with complete valuation clocks. The calculation cannot establish returns from submitting new orders.

The exploratory binary disclosure asks whether withdrawal preceded a cutoff chosen from the anonymous history. On the 160,913 development withdrawals for which status alone leaves ambiguity about the two endpoints, the answer reproduces both exact-event endpoints in 93.1% of cases. Exact event identification can still leave multiple feasible outcomes. On the 13 original dates, the simple first-trade question has lower average width than the rule minimizing worst-case endpoint error. The ordering reverses slightly on the two May files, where the minimax rule leaves 0.844 shares of width per 100 versus 0.864 for the first-trade question. The comparison between the two binary questions is exploratory. The [dated follow-up](docs/withdrawal-sensitivity.md) distinguishes the exploratory design from the two May checks.

[Widths and marks](evidence/withdrawal_summary/frontier.csv) · [Date comparisons](evidence/withdrawal_summary/sessions.csv) · [Binary disclosure](evidence/withdrawal_summary/disclosure_sessions.csv) · [Source checks](evidence/withdrawal/files.csv) · [Coverage](evidence/withdrawal/stocks.csv)

The complete order replay covers 15,606,383 submissions in 46 venue-days. A separate Python reconstruction on 4,436,795 orders agrees in all 12,672 aggregate checks. In the [July quote comparison](docs/quote-check.md), cumulative round-lot prices match the separately reported best price on all 206,615 sampled sides with a positive price in either series. The primary midpoint still uses all displayed sizes. A front-service assumption can exclude the true quantity on NYSE and on the earlier PSX dates. See [interval failures](evidence/withdrawal_summary/frontier.csv).

## Reproduce

The first command requires only the Python 3.12 standard library. The tests also use C++17 and zlib. Typesetting uses Matplotlib and Tectonic. The historical PDF filename is preserved for existing links.

```sh
python3.12 -S -B -m study.withdrawal_summary
make verify PYTHON=python3.12
make paper PYTHON=python3.12
```

For a complete replay from separately obtained inputs see the [equity guide](docs/equity-replay.md). The [design](docs/withdrawal-design.md), [venue extension](docs/withdrawal-venue.md) and [implementation note](docs/withdrawal-interpretation.md) predate the first extension estimates. These are internal records. OpenAI Codex assisted with design, implementation, calculations and drafting. The paper awaits independent review.

## Private historical supplement

The [Kalshi supplement](paper/kalshi-supplement.pdf) retains the earlier favorites and underdogs screen, modeled fees and passive-order scenarios. All eight pooled ask portfolios lose after modeled charges. A fee-free limit order remains an execution scenario. The archive cannot show that such an order was acknowledged or filled. The supplement stands separately from the equity evidence.

[Historical inputs](docs/data.md) · [Execution assumptions](docs/execution.md) · [Full reproduction](docs/replication.md) · [Earlier priority study](docs/price-priority-design.md)

Use `make supplement` for the companion PDF, `make original-equities` for the archived priority analysis and `make reproduce` for the full offline comparison with separately authorized files. No raw feeds, individual order histories, credentials, account data or trading clients are included.
