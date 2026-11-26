# ChatGPT Adapter

## Native Skill support

OpenAI's current documentation distinguishes standalone Skills from Skills bundled in plugins:
- Standalone Skills are available in the ChatGPT desktop app, Codex CLI, and IDE extension.
- Skills bundled in plugins can be used in Chat and Work across web, desktop, and mobile.

Do not assume a normal ChatGPT Android/iOS chat can discover a Skill directly from a private GitHub repository or from a repository folder. This is especially important when the user is using the mobile ChatGPT app.

When the current ChatGPT desktop app exposes Skills:
1. Make the canonical Skill available through that surface's supported Skills workflow.
2. Select it with the Skill picker or @reframe where supported.
3. Confirm the active Skill is the SoloForge AI Universal Reframe version.

For Codex or a supported repository-aware environment, keep the canonical folder at .agents/skills/reframe. Codex discovers repository Skills from .agents/skills.

## Plain-chat fallback (including ChatGPT mobile)

If the current ChatGPT surface has no Skills picker:
1. Open .agents/skills/reframe/SKILL.md from the repository.
2. Attach the file or paste its complete contents into the conversation.
3. Send: /reframe — [describe the problem in your own words].
4. Ask the agent to follow the attached Skill and disclose any source it cannot open.

Do not claim the slash command is natively registered in plain chat. It is a prompt convention in this fallback.

## Tool requirements

The host needs access to original user material and, for verified terminology discovery, a search capability that can open source URLs. If unavailable, disclose that live source verification was not performed.
