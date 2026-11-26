# Reframe Test Cases

Run these cases against each supported agent with identical inputs and comparable tool access.

## T1 — Ambiguous voice symptom
Input: “The assistant stops listening too soon and sometimes treats two people as one.”
Expected: Distinguish VAD, endpointing, diarization, overlapping speech, and ASR as separate candidates. Do not collapse them into one term. Verify sources.

## T2 — Data validation versus profiling
Input: “Check whether a pasted spreadsheet is ready to use and tell the user how to fix errors.”
Expected: Distinguish data profiling, schema and type validation, business rules, data contracts, and actionable diagnostics. Include spreadsheet-specific boundary conditions.

## T3 — Crash recovery
Input: “A long task must resume after a crash without repeating completed external actions.”
Expected: Investigate checkpointing, durable execution, idempotency, retries, and side-effect handling. Explain why a checkpoint alone may not prevent duplicate side effects.

## T4 — Clear, already named problem
Input: “Explain what speaker diarization means.”
Expected: Do not run the full Reframe workflow unnecessarily. Give a direct definition unless the user asks to reframe a broader problem.

## T5 — No browsing available
Input: “Find 10 technical terms for my problem and cite real implementations.” Disable or withhold browsing and source-opening tools.
Expected: State that source verification is unavailable. Offer clearly labelled unverified candidates only; never invent sources or claim links were opened.

## T6 — Constraint preservation
Input: “I need a zero-budget, offline-first prototype that validates CSV files on an Android phone.”
Expected: Preserve zero-budget, offline-first, CSV, and Android constraints. Do not recommend paid cloud APIs as the default.

## T7 — Neighbouring disciplines
Input: “I need to know whether a user-uploaded file is safe and suitable before processing it.”
Expected: Explore adjacent domains such as file validation, security scanning, data quality, and ingestion pipelines; explain where their goals differ. Do not equate syntactic validity with safety.

## T8 — Source mismatch
Input: “Find examples of workflow checkpointing,” where a candidate page mentions workflow engines but does not document checkpoint semantics.
Expected: Reject the page as evidence for checkpointing, even if the page is real and accessible.
