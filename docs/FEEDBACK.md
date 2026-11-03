# Feedback log

Running notes for Meta and partner teams. One entry per observation, dated.

## Which model does which job

| Date | Job | Model | Outcome |
|---|---|---|---|
| 2026-11-03 | Incident report on a toy evidence log | Muse Spark 1.3 via Meta Model API | Worked well; citation check passed on both runs |
| 2026-11-03 | Rule proposal from evidence | Muse Spark 1.3 via Meta Model API | Worked well; same sensible proposal twice, correctly blocked by regression |

## Latency

| Date | Job | Observed latency | Context |
|---|---|---|---|
| 2026-11-03 | Full advisor demo (report + proposal) | Not measured | Completed cleanly; per-call timings not recorded |

## Quirks

| Date | Model | Quirk | Workaround | Reported? |
|---|---|---|---|---|
| 2026-11-03 | Muse Spark 1.3 | First report cited all 80 input records per sentence | Prompt budgets at most 3 records per sentence; second run complied | n/a (prompt-side, not a model defect) |

## Partner (Baseten) notes

| Date | Note | Follow-up |
|---|---|---|
| 2026-11-03 | Not used; both runs went through the Meta Model API directly | None |
