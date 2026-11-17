# Ruj Operating Model — internal pilot

Owner-approved Idea #012 pilot, 2026-10-02. Existing SoloForge rules remain authoritative.

| Name | Responsibility | Output |
|---|---|---|
| คุณรุจ | Scope, criteria, coordination, closure | SPEC / DONE or BLOCKED |
| ป้ารุจ | Scoped implementation | READY_FOR_QA |
| จ่ารุจ | Evidence-based read-only QA | PASS / FAIL / BLOCKED |
| ยามรุจ | Read-only architecture/product review | APPROVED / REWORK_REQUIRED |

Run SPEC → BUILD → QA → REVIEW → DONE, returning failures to BUILD. Use independent agent contexts when available, and record the mode. A single-agent role pass is SELF_REVIEW, not independent QA. No simultaneous writers. Any change after QA needs affected checks again. Fictional personalities do not waive gates.

## Web Preview gate before APK

For applications that support Flutter Web, include a browser-based Web Preview in QA before building the native Android APK:

1. Run the existing app in a local browser preview, or use an already-authorized preview URL.
2. Inspect the changed screen at desktop and mobile viewport sizes; check layout, width, spacing, overflow and readability.
3. Record the tested revision/SHA, preview method, viewport sizes and observable PASS/FAIL evidence.
4. Only after the applicable Web Preview checks pass, proceed to Android APK build and native device/emulator smoke tests.

Constraints:
- Web Preview is conditional on actual Flutter Web compatibility. If the app or a required plugin is unsupported, record NOT APPLICABLE with the reason and continue the native Android path; do not force a rewrite or add dependencies just to make Web Preview work.
- Do not create new hosting, deploy, publish, enable billing, or add paid services to provide a preview. Use local preview or an existing authorized preview environment only.
- Web Preview does not replace Android verification. Native rendering, plugins, permissions, navigation and device behavior still require Android testing.
- If the changed UI is not visible in the preview or the preview uses a different/unverified revision, mark it NOT VERIFIED rather than PASS.

This is an internal workflow, not customer-facing branding or a running service. Do not infer production readiness from a local test. Start with scoped LeadFlow audit `LF-001`; record evidence in `.ai/ruj/LF-001.md`. Keep the metrics CSV blank until observations exist. Compare 5–10 tasks before adding orchestration.
