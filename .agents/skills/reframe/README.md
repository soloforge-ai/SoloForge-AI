# Universal Reframe Skill

Portable, instruction-first Agent Skill for discovering the established problem class and domain vocabulary behind an idea described in plain language.

## Canonical source
The canonical instructions are in .agents/skills/reframe/SKILL.md. Keep this as the single source of truth. Platform adapters explain loading and invocation; they must not fork the workflow.

## Supported environments
- ChatGPT desktop app: standalone Skills are supported on the documented desktop surface. ChatGPT mobile chat does not automatically load this repository folder; use the attached-file/paste fallback. Skills bundled in plugins have a different availability model. See adapters/chatgpt.md.
- Codex: discovers repository Skills from .agents/skills.
- Claude Code: a thin native loader under .claude/skills/reframe points to the canonical file. See adapters/claude.md.
- claude.ai: custom Skill upload is available only on supported plans/workspaces with code execution enabled. See adapters/claude.md.
- Gemini CLI: discovers .agents/skills as a workspace Skill alias.
- Gemini Enterprise app: do not assume the web/mobile app loads repository Skill folders. Use the manual fallback in adapters/gemini.md.

## Invocation
- Native Skill host: select or invoke the installed skill using that host's supported mechanism.
- Plain chat surface: send /reframe followed by the problem description, and provide SKILL.md if the surface cannot load repository skills.

The text /reframe is a portable prompt convention, not a guarantee that every chat product implements custom slash commands.

## Design and cost
- Instruction-only; no runtime, API, external service, or package dependency.
- Research uses capabilities already available in the host.
- Never claim a source was checked unless it was opened.
- Reframes the problem; does not automatically implement it.
- No additional budget or subscription required.

## Contents
- SKILL.md — canonical workflow and quality gate.
- references/ — source verification and output schema.
- adapters/ — platform-specific loading and invocation.
- examples/ — illustrative problem prompts and framing directions.
- tests/ — repeatable test cases and evaluation rubric.
