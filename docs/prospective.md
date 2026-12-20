# Offline scorer for NBA-v2

[The amendment](../protocol/amendment.md) and [parameters](../protocol/nba-v2.json) supersede the [v1 history](../protocol/README.md). The original v1 files have not been rewritten. The scorer is offline. It will not read outcomes before the exclusive end on July 1, 2029 UTC. There is no automatic collection or trading. No prospective results exist.

The date window, side, price band, clock, quantity, idle-trigger rule and extra cent remain fixed. The internal methodology amendment precedes the December 21, 2026 start. It is not an external registration. If licensed, contemporaneous coverage from the start is unavailable, the experiment is inconclusive. A later reconstruction of the schedule does not satisfy this protocol.

## Inputs

All timestamps must carry an explicit UTC offset. The outcome-free roster is a chronological JSON array containing one record per stable fixture. Freeze its bytes before joining any outcomes. Maintain the original announcement, a record of reschedules, independent evidence of listing and halt status, and the sequence history behind each book.

| Field | Meaning |
|---|---|
| fixture, event, start | Unique stable fixture ID, unique NBA event ticker and the first eligible scheduled start. The same event or contract cannot occur twice. |
| schedule_source, published, first_observed | Retained announcement reference, publication time and time the researcher first saw the fixture. For usable decisions the order is publication, observation, then signal. |
| tickers | Exactly two participant tickers. Each must extend the same event ticker by one distinct participant suffix. Use the alphabetical first. |
| exception | Optional late_listing, missing_schedule, halt or missing_decision with no quote fields. Keep the independent fixture and listing crosswalk even for exclusions. A missing start that prevents checking window membership makes the study inconclusive. |
| decision, entry | Complete as-of YES books at the signal and 60 seconds later. The submission side stays fixed. A missing entry or less than one displayed contract on the chosen side is idle. |
| fee_known, fee_effective, fee_source, fee_verified, bps, quantum | Document when the fee was knowable and effective, its source, an affirmative verification flag, the effective quadratic rate in basis points, and debit rounding increment in ten-thousandths of a dollar. |

Each book has ticker, source, received, asof, sequence_complete, bid, ask, bid_size and ask_size. Both sizes must be positive. Prices use integer ten-thousandths of a dollar and sizes use integer hundredths of a contract. NO purchases use YES bid size. The latest verified receipt must follow fixture observation and precede or equal the deadline. Preserve an as-of sequence check. Treat an incomplete decision as a recorded exception and an absent or incomplete entry as null. Never replace missing information with a later update.

Validate each decision and entry jointly. A receipt earlier than the observed decision update is invalid. A receipt at or before the decision cutoff is admissible only as the identical last observation carried forward. Tied conflicting snapshots cannot be rescued by a later sequence number when that observation was already available at the decision cutoff. For a single source and optional session, an integer seq on either record requires one on both. It cannot decrease or identify two different states. If source or session changes, require resync_verified, a resync_source and a resync_at time strictly after the decision cutoff and no later than the entry receipt. These checks reject contradictory records even with an affirmative external attestation. They do not authenticate the underlying stream.

The independent reconciliation object must have source, sha256 of the exact roster bytes, protocol_sha256, sealed_at and a fixtures array with the independent fixture, event, start and tickers crosswalk. It must also carry affirmative checks for coverage_from_start, permitted_use, chronology_verified, no_interim_analysis, weekly_independence_supported and outcome_free_roster. Retain an independent audit trail to support each check. The program checks internal consistency and cannot authenticate an attestation. The seal applies to the completed outcome-free file after the exclusive end. It does not replace contemporaneous evidence for each earlier record.

The outcomes array contains exactly one record per fixture with fixture, event, the chosen ticker, final, final_at and source. For every entered order include exactly one of yes_units for a binary or fractional payout or refund_units for documented cash returned after unrecovered fees. Both use ten-thousandths of a dollar. Missing or pending labels block scoring.

## Evaluation

After the full window and all official settlements, run once with a new private output path outside the repository.

```sh
python -m study.prospective --roster /path/to/frozen.json \
  --reconciliation /path/to/independent.json --labels /path/to/outcomes.json \
  --out /path/to/final-result.json
```

The scorer checks both coverage and informational exposure. The 210-trigger example in the [synthetic tests](../tests/test_prospective.py) has just three entries and returns inconclusive for every outcome pattern. Under the maintained conditional independence assumption, the new final test uses a nonnegative mixture of fixed products with a finite-sample expectation bound. See the [amendment](../protocol/amendment.md) for the proof and [synthetic pass rates](../tables/protocol_power.csv) for power limitations. Do not report a negative result as proof that all smaller opportunities are absent.
