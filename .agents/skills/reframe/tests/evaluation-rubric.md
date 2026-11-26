# Reframe Evaluation Rubric

Score each dimension from 0 to 2. Maximum: 20.

| Dimension | 0 | 1 | 2 |
|---|---|---|---|
| Intent preservation | Changes the goal | Minor drift | Preserves outcome and constraints |
| Problem classification | Wrong or absent | Plausible but weak | Clear and evidence-based |
| Ambiguity handling | Hides ambiguity | Alternatives without signals | Distinct alternatives and diagnostic signals |
| Terminology accuracy | Incorrect terms | Mostly accurate | Precise definitions and boundaries |
| Ranking quality | Arbitrary | Some prioritization | Ranked by solution impact |
| Real-world examples | Invented or irrelevant | Real but weak fit | Real and directly relevant |
| Source verification | Snippets or unopened links | Partial checking | Every cited URL opened and claim-fit checked |
| Cross-domain insight | No useful transfer | Generic analogy | Useful transfer plus explicit limits |
| Missing considerations | Misses critical risks | Generic checklist | Relevant, prioritized gaps |
| Rewritten brief | Not actionable or over-prescriptive | Usable with gaps | Precise, constraint-preserving, implementation-neutral |

## Acceptance threshold
- PASS: 17–20, with no zero in Source verification, Intent preservation, or Terminology accuracy.
- REVIEW: 13–16, or any critical dimension scored 0.
- FAIL: 0–12, fabricated citations, or a claim that sources were verified when they were not.

## Fair comparison
- Give each agent identical input and the same original files.
- Give each agent equivalent browsing and source-opening capability where possible.
- Record unavailable tools rather than penalizing an agent for a capability it did not have.
- Evaluate claim-to-source fit, not citation count.
- Do not reward verbosity or obscure terminology.
