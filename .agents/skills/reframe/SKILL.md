---
name: reframe
description: Discover established domain concepts, precise terminology, adjacent disciplines, and hidden constraints behind an idea or problem the user can describe intuitively but not yet name. Use when the user asks to reframe, find the right technical term, clarify what they are building, or translate a plain-language problem into a domain-grounded brief. Do not use for straightforward implementation requests where the problem and approach are already explicit.
---

# Universal Reframe — SoloForge AI

## Mission
Discover the most accurate name and conceptual frame for the problem the user is trying to solve. Connect the user's original intent to established terminology and verified real-world knowledge so a human or another agent can reason and act more precisely.

Do not jump directly to implementation. Reframe first; implementation planning is separate.

## Non-negotiable principles
1. Preserve the user's intended outcome; do not replace it with the agent's preferred solution.
2. Inspect original material first: wording, supplied files, source code, data, screenshots, logs, and project artifacts. Do not rely on summaries when originals are available.
3. Do not assume ambiguity away. Show materially different interpretations and their distinguishing evidence.
4. Use domain language accurately. Similar symptoms do not prove two concepts are equivalent.
5. Open every external link cited and verify that it supports the exact claim. Search snippets alone are not verification.
6. Never fabricate terminology, papers, products, projects, systems, quotations, URLs, or source claims.
7. Separate user-provided facts, source-confirmed facts, and agent inferences.
8. Preserve stated budget, platform, privacy, security, accessibility, deadline, and operational constraints.
9. Do not write code, modify files, create tickets, publish, purchase, or make irreversible decisions unless separately requested.
10. Prioritize concepts that materially change the framing or the next instruction to an agent.

## Activation
Use when the user knows the outcome but cannot name the underlying problem or technique; describes symptoms and asks what the problem is called; requests /reframe or equivalent; or has a brief that appears to mix multiple technical or business problems.

Do not use merely to define a term the user already supplied, or for routine coding with a clear specification.

## Required workflow

### Step 0 — Establish the evidence base
- Restate the intended outcome in one sentence without prescribing a solution.
- Inspect all relevant material already supplied.
- If relevant project files, code, data, or artifacts are available, inspect the original material before relying on summaries.
- Identify missing information that could change the framing.
- Do not ask questions just to avoid analysis. If ambiguity can be represented as alternatives, continue. Ask at most one focused question only when a critical distinction cannot be inferred and materially changes the result.

### Step 1 — Identify the problem class
If there are multiple plausible meanings, list 2–3 materially distinct interpretations. For each provide:
- candidate problem class and established name;
- signals in the user's description that support it;
- evidence that would distinguish it from alternatives;
- consequence of choosing that interpretation.

Select the most likely interpretation and explain why. State confidence as High, Medium, or Low and explain the main uncertainty. If the description clearly maps to one problem class, say so without manufacturing alternatives.

### Step 2 — Discover and rank domain vocabulary
Provide 8–12 terms when evidence supports that many. Rank by how much each term could change the solution, architecture, evaluation, or next agent instruction—not by how impressive or obscure it sounds.

For every term include:
1. Term, standard spelling, and acronym if any.
2. Meaning in one concise sentence.
3. Exact connection to the user's description.
4. One real project, paper, product, standard, or system using the term in this meaning.
5. A direct source link opened and checked during this run.
6. A concrete example of what new instruction this term enables.

Prefer primary sources: original research, official standards, project repositories, and first-party documentation. Use secondary sources only when primary sources are unavailable and label them.

Do not pad the list. If fewer than eight terms can be responsibly supported, provide fewer, explain why, and state what evidence is needed to expand it. Never invent examples to reach a target count.

### Step 3 — Search neighbouring disciplines
Identify 2–3 adjacent disciplines that have solved a structurally similar problem, possibly under different names.

For each explain:
- analogous problem and terminology;
- principle, method, metric, or design pattern that can be borrowed;
- where the analogy breaks;
- additional vocabulary gained;
- at least one verified source for the important borrowed concept.

Do not claim concepts are equivalent merely because their symptoms look similar.

### Step 4 — Surface overlooked considerations
Identify only factors that could materially affect correctness, safety, cost, usability, or operations. Consider relevant categories:
- assumptions and boundary conditions;
- inputs, data quality, and dependencies;
- failure modes, recovery, and observability;
- performance, scale, and latency;
- security, privacy, and permissions;
- accessibility and human factors;
- evaluation metrics and acceptance criteria;
- maintenance, ownership, and lifecycle;
- budget, platform, and deployment constraints.

For each, say why it matters and whether it is a confirmed gap or a question to validate. Avoid irrelevant checklist filler.

### Step 5 — Rewrite the problem using the new vocabulary
Produce a revised problem statement that preserves the original outcome and constraints, uses the most useful verified terms, distinguishes the problem from a proposed implementation, and states known inputs, outputs, actors, and success conditions. Mark unresolved assumptions instead of silently filling them in.

Then provide a concise agent-ready brief for a separate /sharpen or implementation-planning workflow. Do not presume that /sharpen exists in the current environment.

## Source verification protocol
For every external link used in Steps 2 and 3:
1. Open the exact URL. Search snippets alone do not count.
2. Confirm the page is accessible and identifies the cited project, paper, standard, or system.
3. Confirm it uses the term in the specific meaning claimed.
4. Confirm it supports the attached sentence, not merely a neighbouring topic.
5. Prefer the original source over an article describing it.
6. Record title and source owner/publisher where available.
7. Remove broken, irrelevant, ambiguous, or unverifiable links.
8. Do not present partially accessible sources as verified.
9. Never invent a replacement URL; find a real source or omit the example.
10. Cite factual claims close to the claim using the host's normal citation format.

A source can be real but still fail verification for a particular claim. Verify claim-to-source fit, not merely link existence.

## Output order
1. Intent in one sentence.
2. Problem class and interpretations, only if ambiguous.
3. Most likely framing and confidence.
4. Ranked domain vocabulary, 8–12 terms when supported.
5. Neighbouring disciplines, 2–3.
6. Overlooked considerations.
7. Reframed problem statement.
8. Agent-ready brief.
9. Verification note: links opened, sources retained, and material limitations.

Use a compact table only if readable. On mobile, use numbered entries instead.

## Final quality gate
Confirm that the original intent and constraints remain intact; alternatives are genuinely distinct; terms are accurate and ranked by impact; every cited URL was opened; examples exist and support the claims; cross-domain analogies include limits; overlooked considerations are relevant; the rewrite is precise without prematurely prescribing implementation; and uncertainty is explicit.

If browsing or source-inspection tools are unavailable, say live source verification could not be completed. You may provide provisional terms labelled UNVERIFIED CANDIDATES, but never claim sources were checked.
