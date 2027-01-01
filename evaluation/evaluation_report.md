# Evaluation report — Ghost Data Still Exists

## Run under evaluation

- Dataset requests processed: **518** (`case_33` through `case_550`, numeric sort order).
- Output schema: passed local validation; exactly `case_id`, `deletion_status`, `steps_json`; each steps value parses as a JSON array and each step has the seven required fields. Non-empty evidence IDs were checked against `evidence_files.csv`.
- Output status counts: **20 COMPLETE**, **498 INCOMPLETE**, **0 NOT_APPLICABLE**.
- Evidence parser improvements in this revision: log correlation joins identifiers only within the same `trace_id` and file; the resource's own log line retains its own result/time so unrelated events in a trace do not overwrite its state; JSON records, SQL/text lines, user IDs, email aliases, and evidence provenance are extracted.
- External model calls: none. This remains a local deterministic rules baseline, not an LLM run.

## Evaluation against supplied 32-case sample output

The implementation was run on `sample_deletion_requests.csv` and compared with `sample_output.csv`.

| Metric | Result | How measured |
|---|---:|---|
| Case/status accuracy | **22/32 = 68.8%** | Exact match of `deletion_status` against supplied sample output |
| Exact step-sequence accuracy | **0/32 = 0%** | Entire ordered JSON step arrays compared for exact equality |
| Position-aligned step-field agreement | **385/945 = 40.7%** | For step positions that exist in both arrays, compare the seven required fields; this is a simple baseline metric, not semantic alignment |

The trace-aware parser is a technical improvement in evidence correlation, but it did **not** improve the supplied sample score in this run compared with the earlier baseline. The sample cases use a small, illustrative subset and the exact step sequence remains poor. Do not treat this output as competition-grade verified.

## Three custom cases / policy checks

1. **Unmatched subject (synthetic test):** a synthetic email absent from identities, history, activity, and evidence must return `NOT_APPLICABLE` and `[]`.
2. **Residual data found:** when a matched resource is supported by evidence of presence, output includes a finding and proposed remediation; remediation has blank `evidence_id` because it has not actually been executed.
3. **Retained security audit:** a `security_service` record must not be assigned `DELETE_RECORD`; it is represented as retained/present during verification.
4. **Output integrity:** 518 rows, numeric case sorting, allowed status values, valid JSON arrays, consecutive step numbers, required fields, and valid evidence references.

These are policy and format checks, not proof that every generated case is semantically correct. The four automated tests were run successfully for this package revision (`Ran 4 tests ... OK`). The unmatched-subject test isolates evidence collection with a mock to avoid repeatedly parsing the entire evidence folder. Run `py -m unittest discover -s evaluation -p "test_project.py" -v` after placing the dataset in `./dataset` and generating `output.csv` to rerun automated checks.

## Known failures and risks

- Resource matching remains heuristic and can associate incomplete, ambiguous, or historical observations with a request.
- Image/PDF extraction depends on local `tesseract` and `pdftotext`; OCR can miss text and the parser continues if these tools are absent.
- Evidence time, event time, and snapshot time may not be directly comparable; conflicting snapshots need a stronger recency/confidence model.
- Some links are indirect (phone hashes, exports, tickets, shared support messages, backup restore flows) and are not fully modeled as a provenance graph.
- Rule-specific handling is incomplete, particularly legal holds, retention windows, shared support-message redaction versus subject-only attachment deletion, and backup restore blocking.
- The output status distribution is conservative: most cases remain `INCOMPLETE` when a complete evidence chain is not established.
- The sample output has only 32 cases and its exact step sequences are not reproduced. Metrics should not be interpreted as reliable generalization performance.

## Improvements still needed

1. Build typed parsers for all JSON, SQL, log, PDF, and image formats.
2. Normalize resource IDs and distinguish service instance names from actual data resources.
3. Build an identity/resource graph with source provenance and timestamp confidence.
4. Implement each `deletion_rules.csv` rule as a tested state machine, including legal holds, backup restore blocking, shared support-message redaction, and account tombstones.
5. Add semantic step alignment and precision/recall, then expand the labeled evaluation set beyond 32 cases.
6. If an LLM is added, use schema-constrained output, deterministic evidence citations, and actual provider token/cost telemetry. No LLM was called in this run.
