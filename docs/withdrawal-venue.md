# Additional transfer check on two July sessions

The ITCH design is unchanged. As of December 20, 2026 UTC I have used the directory listings and inspected the schema of the first administrative records in channel 1 of two public TAQ feeds. I have not measured their trading or order outcomes. This addendum fixes a separate check on two additional dates and two venues. These dates are adjacent and give little calendar replication.

## Files and sample

Use all 40 July 1 and 2, 2026 integrated-feed files for NYSE and NYSE National listed in [the inventory](../design/validation_channels.csv). Use the symbol list fixed for MAY15 in the ITCH roster, without looking at trading. Report each venue and date separately. Distinguish the original five, the next 27, and the directory draw. Retain absent or inactive names in the coverage ledger. Do not fill from a different date. Match the same-stock comparison only on stocks with valid samples on both venues.

Use native per-symbol message order and the published TAQ Integrated Feed definitions. Preserve order identities to reconstruct and grade the book. Count executions of displayed orders only. Keep modifications at the original rank when they retain position, with quantity reductions treated as withdrawals. Treat repricing, replacement, any size increase or loss of position as retirement and a new arrival. Do not assume numeric identifiers measure rank on these feeds. Require the prior best, a positive uncrossed book, and the full-message increase at the new price. Use 09:35 to 15:55 Eastern, 60 seconds, and the original termination rules. Check session changes, breaks, missing sequences, resets and unresolved references. If an issue affects reconstruction and cannot be repaired by the specification, quarantine that stock-session and state the reason. Post a record of technical interpretation choices before scoring.

## Expected comparison

Compare the same stock's withdrawal uncertainty under removal with unrestricted priority and under ordinary front service with different-price exceptions. The first model is the robust comparison across venues. Both comparisons give bounds on the coarsened quantities only. Check every implication against the identified tag. Report invalid or contradictory implications and erroneous calls, with open or vacuous fallback rather than dropping hard cases. Expect the stronger model to be less reliable on NYSE than on NYSE National because the allocation rules differ. Never use an observed outcome to choose the priority model within a venue.

Report status-only, one-second, exact anonymous occurrence, and full retirement balance when supported. Score quantity uncertainty and the zero-threshold signed valuation diagnostic for compatible and invalid records. No inference on the causal effect of an allocation rule, on venue profitability or on other dates is intended. This is an internal follow-up with historical data.
