# Installation and portability notes

## Canonical location
The canonical Skill is .agents/skills/reframe. Keep one source of truth.

## Native discovery paths
- Codex: repository .agents/skills/reframe.
- Gemini CLI: repository .agents/skills/reframe (interoperable alias).
- Claude Code: repository .claude/skills/reframe is a thin loader that reads the canonical .agents/skills/reframe/SKILL.md.

## ChatGPT
Native Skills are available only on supported ChatGPT surfaces and eligible workspaces/plans. When available, install or expose the canonical Skill through the supported workflow. Otherwise use the plain-chat fallback in chatgpt.md.

## Gemini Enterprise app
Gemini Enterprise web/mobile is not assumed to support filesystem-based Agent Skills. Use the attachment or paste-in fallback in gemini.md unless the specific tenant provides a supported Skill/Gem feature.

## Portability rule
Never maintain separate copies of the full workflow. Update the canonical SKILL.md and references first; platform loaders remain minimal.
