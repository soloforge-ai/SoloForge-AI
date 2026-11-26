# Example: Data Readiness Checker

## User's plain-language problem
“I want users to paste spreadsheet data into a template. It should tell them whether the columns, structure, and data types are correct and whether the data is ready for the next step. If something is wrong, it should explain what failed and how to fix it.”

## Reframe directions to investigate
These are candidate terms to research, not pre-verified findings:
- Data profiling
- Schema validation
- Data type inference
- Data quality rules
- Data contracts
- Data validation
- Data quality dimensions
- Explainable validation
- Data observability
- Data pipeline quality gates

## What a good result should distinguish
- Structural conformance versus semantic or business-rule validity.
- Type inference versus strict type validation.
- Row-level errors versus column-level and dataset-level failures.
- A one-time readiness check versus ongoing data observability.
- A validation report versus an actionable remediation workflow.

## Hidden considerations to test
- Empty cells, nulls, mixed types, locale-specific dates and decimal separators.
- Duplicate headers, missing columns, extra columns, whitespace and encoding.
- Formula cells versus displayed values.
- Large files and spreadsheet-specific limits.
- Whether users can fix errors without destroying original data.
- Clear pass, warning, and fail criteria with representative test fixtures.

## Success signal
The rewritten problem describes a repeatable data-readiness assessment with explicit schema, type, quality, and business-rule checks plus actionable diagnostics—only if research confirms those concepts fit the actual requirements.
