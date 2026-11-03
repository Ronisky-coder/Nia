# Meta model usage

How Nia uses Meta models. Entries below are from the hackathon demo runs (Nov 2026).

## Which model does which job

| Job | Model | Plane | Authority |
|---|---|---|---|
| Incident reports on evidence logs | Muse Spark 1.3 (Meta Model API) | Advisory | Draft only; shown as evidence only if every claim cites log records (`check_report`) |
| Rule proposals from evidence | Muse Spark 1.3 (Meta Model API) | Advisory | Proposal only; human review + regression + signing required |

Both jobs ran through `examples/advisor_demo.py` with `NIA_PROVIDER=meta`. No other model was used.

## Latency

Not measured. Both demo runs completed without timeouts; per-call timings were not recorded.

| Job | p50 | p99 | Notes / date |
|---|---|---|---|
| Incident report + proposal (one demo run) | — | — | Not measured; completed cleanly, Nov 2026 |

## Quirks and workarounds

- First run: the report cited all 80 input records in every sentence (technically passing, unreadable). Workaround: the prompt now budgets at most 3 records per sentence; the second run complied with representative picks (first/middle/last).
- Both runs proposed the identical rule (TOY-ZONE-02) from near-identical evidence; regression blocked it both times (correct — see D0012/D0013).
- Not verified whether the endpoint honored `reasoning_effort="medium"` (the client falls back silently if rejected).

## Partner (Baseten) notes

- Not used: both runs went through the Meta Model API directly (`NIA_PROVIDER=meta`). No Baseten endpoint, comparison, or issue to report.
