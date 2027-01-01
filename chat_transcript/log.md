```
Ghost Data Still Exists — local run log
```

```
Dataset: 518 deletion requests, case_33 through case_550.
Command: py code/main.py --dataset dataset --output output.csv --audit-report
evaluation/run_audit.csv
Result: generated 518 rows.
Status counts: COMPLETE=20, INCOMPLETE=498, NOT_APPLICABLE=0.
Validation: schema, JSON parsing, required step keys, numeric sort order, and
evidence-reference checks passed locally.
Evidence parser: joins identifiers within a single trace_id/file and preserves
resource-line state/time.
Sample evaluation: 22/32 status matches (68.8%); 0/32 exact step sequences;
position-aligned field agreement 385/945 (40.7%).
Model usage: no external LLM/API calls; token usage 0; API cost $0.00.
Limitations: not competition-grade verified; evidence matching and rule-state
modeling need further work.
```

