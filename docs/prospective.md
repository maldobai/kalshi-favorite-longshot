# Offline scorer for NBA-v1

The [frozen rule](../protocol/README.md) and [parameters](../protocol/nba-v1.json) govern. This is a specification for one future paper test. It neither collects data nor sends orders. The CLI refuses interim scoring before July 1, 2029 UTC. No prospective observations are included.

After the window closes and all outcomes are final, an authorized researcher can run the following once, with independently reconciled local inputs.

```sh
python -m study.prospective --roster /private/frozen.json \
  --reconciliation /private/independent.json --labels /private/outcomes.json \
  --out /private/final-result.json
```

All times are ISO 8601 strings with an explicit UTC offset. The roster is a JSON array with one row per stable fixture ID. Freeze it before joining labels. Retain source records for independent audit, including schedule revisions, halts, quote continuity, and all decisions to exclude a fixture.

| Field | Definition |
|---|---|
| fixture, start | Unique fixture ID and the original scheduled start, within the fixed UTC window |
| published, first_observed | Publication and local observation time for the first eligible schedule. Both must precede or equal the decision deadline. |
| tickers | Two contemporaneous team tickers. The scorer selects the alphabetically first. |
| exception | Optional documented late_listing, missing_schedule, halt or missing_decision. A missing schedule needs a dated roster reference for window membership. Such rows have no books and count against coverage. |
| decision, entry | As-of book objects at exactly 30 and 29 minutes before start. A trigger with a missing entry is idle. |
| fee_known, fee_source, bps, quantum | Time and source of the effective fee, multiplier-adjusted quadratic basis points and rounding increment in ten-thousandths of a dollar. Only required on entries. |

Every book object includes ticker, received, asof, sequence_complete, bid and ask. The first time is the last eligible receipt. The asof time is the exact decision or entry deadline. Prices use integer ten-thousandths of a dollar. Entry books also carry bid_size and ask_size in hundredths of a contract. The NO purchase uses YES bid size. The input preparer must provide the latest complete quote at the deadline and document any gap. A gap cannot be filled by looking ahead. Incomplete decisions belong in the exception log. Incomplete entries on triggers receive zero profit.

The reconciliation object contains source, fixture_ids and sha256, the exact byte digest of the frozen roster. Its fixture list must come from an independent contemporaneous source. The label array has exactly one row per fixture with fixture, final, final_at and source. For a modeled entry, add the selected ticker and either yes_units for the official YES settlement or refund_units for the documented cash returned net of unrecovered fees. Both are integer ten-thousandths of a dollar. A scalar payout is retained. Pending or missing outcomes block evaluation.

The scorer reports coverage, dispositions, trigger and week counts and spend. With all evidentiary gates satisfied, it reports the mean, standard error and one-sided test using UTC weeks of decision. A positive conclusion additionally requires profit after the specified one-cent stress per modeled entry. The software can check a file digest and internal chronology. It cannot authenticate the external roster, establish rights, prevent unofficial analyses, or prove that a quote could have been filled. Missing provenance makes the exercise inconclusive. Artificial cases in [the tests](../tests/test_prospective.py) are the only results of running the scoring logic to date.
