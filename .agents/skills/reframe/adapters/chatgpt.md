# ChatGPT Adapter

## Native Skill support
OpenAI documents Agent Skills for ChatGPT and Codex, but availability and installation vary by product, plan, workspace settings, and surface. Do not assume a normal ChatGPT mobile chat can discover a Skill directly from a private GitHub repository.

When the current ChatGPT surface exposes Skills:
1. Make the canonical Skill available through that surface's supported Skills workflow.
2. Select it with the Skill picker or @reframe where supported.
3. Confirm the active Skill is the SoloForge AI Universal Reframe version.

For Codex or a supported repository-aware environment, keep the canonical folder at .agents/skills/reframe. Codex discovers repository Skills from .agents/skills.

## Plain-chat fallback
If the current ChatGPT surface has no Skills picker:
1. Open .agents/skills/reframe/SKILL.md from the repository.
2. Attach the file or paste its complete contents into the conversation.
3. Send: /reframe — [describe the problem in your own words].
4. Ask the agent to follow the attached Skill and disclose any source it cannot open.

Do not claim the slash command is natively registered in plain chat. It is a prompt convention in this fallback.

## Tool requirements
The host needs access to original user material and, for verified terminology discovery, a search capability that can open source URLs. If unavailable, disclose that live source verification was not performed.
