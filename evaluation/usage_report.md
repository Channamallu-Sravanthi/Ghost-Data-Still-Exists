# Usage report — actual included run

## Execution record

- Task: generate deletion audit output for all 518 supplied requests.
- Execution mode: local deterministic Python rules engine (`code/main.py`) with trace-aware log correlation.
- Model/provider: **none**; no hosted model was invoked.
- External model/API calls: **0**.
- Prompt/completion tokens: **0 / 0** (no model request occurred; the local prompt policy is documentation only).
- Model/API cost: **$0.00**.
- Dataset transmitted to external services: **no**.
- Local optional evidence tools: `pdftotext` and `tesseract` were available and used for PDF/image text extraction.
- Output: 518 rows; 20 `COMPLETE`, 498 `INCOMPLETE`, 0 `NOT_APPLICABLE`.
- Sample evaluation: 32 sample cases; status accuracy 22/32 (68.8%); exact step sequence 0/32.

This report records actual local execution and evaluation. It does not claim an LLM-based run or invent token/cost numbers. If a model provider is added later, regenerate this report from actual provider usage logs, including model name, provider, call count, token usage, and billed cost.
