# Ghost Data Still Exists — Evidence-led deletion audit

This project reads the supplied deletion-request dataset and generates an `output.csv` with one row per case. It correlates identity history, system activity, evidence-file references, structured JSON records, logs, SQL text, and (when installed) PDF/image text extraction. The reported workflow status is treated as a claim, not as proof of deletion.

## Contents

- `code/main.py` — runnable evidence correlation and output generator.
- `config/config.json` — local-run configuration; no credentials are stored.
- `prompts/audit_agent.md` — agent policy and output contract.
- `evaluation/evaluation_report.md` — sample-set evaluation, custom cases, known failure modes, and next steps.
- `evaluation/usage_report.md` — actual usage/cost record for the included run.
- `evaluation/run_audit.csv` — per-case diagnostic summary from the included run.
- `chat_transcript/log.txt` — run and validation log.

The dataset is intentionally **not** included in this source package. Keep the provided dataset in a separate folder named `dataset/` beside this README.

## Requirements

- Python 3.10 or newer.
- No pip packages are required; the core program uses the Python standard library.
- Optional for reading evidence beyond text/JSON/CSV: Poppler `pdftotext` for PDFs and Tesseract OCR for images. If either tool is missing, the program continues but may miss information in those files.

## Run on Windows

1. Extract `code.zip` to a folder, for example `GhostDataProject`.
2. Extract your original `dataset.zip` into that folder. The folder layout should be `GhostDataProject\dataset\deletion_requests.csv` and `GhostDataProject\dataset\evidence\...`.
3. Open that folder in VS Code.
4. Open **Terminal → New Terminal** and run:

   ```powershell
   py code/main.py --dataset dataset --output output.csv --audit-report evaluation/run_audit.csv
   ```

5. Confirm the terminal says it generated 518 cases. The generated `output.csv` is the file to inspect/submit separately.

On Windows, `py` works even when `python` is not on PATH. On macOS/Linux, use `python3` instead of `py`.

## Output contract

`output.csv` has exactly these columns, in this order:

- `case_id`
- `deletion_status` (`COMPLETE`, `INCOMPLETE`, or `NOT_APPLICABLE`)
- `steps_json` (a JSON array; each step has `step_no`, `phase`, `system_id`, `resource_id`, `operation`, `state`, and `evidence_id`)

Rows are sorted numerically by case ID. The program does not execute deletion actions: remediation steps are recommendations for an operator, not actions performed against a production system.

## Important limitations

This is a deterministic evidence-correlation baseline, not a hosted LLM agent. It does not call an external model or send the dataset anywhere. Correlation is heuristic: ambiguous or conflicting evidence can produce false positives/negatives, and the included evaluation shows that step-level matching against the supplied sample output needs improvement. Review the evaluation report before treating the output as final challenge-grade results. Do not represent its current accuracy as perfect or as independently verified.
