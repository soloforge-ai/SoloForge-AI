# Claude Adapter

## Claude Code
The repository includes a thin native loader at .claude/skills/reframe/SKILL.md. Claude Code discovers project Skills from .claude/skills; the loader directs Claude to the canonical Skill under .agents/skills/reframe/SKILL.md.

1. Open the SoloForge AI repository in Claude Code.
2. Confirm both the native loader and canonical SKILL.md are present.
3. Invoke /reframe followed by the user's problem.
4. If the Skill list is stale, reload or restart the session using the supported Claude Code workflow.

## claude.ai
For a Claude web workspace that supports custom Skills:
1. Package the canonical .agents/skills/reframe directory as a ZIP, preserving its folder name and references.
2. Upload it through the workspace's supported custom Skill interface.
3. Invoke the Skill using the interface's selector or normal task language.

Do not claim a private GitHub repository is automatically mounted in claude.ai. The uploaded package must include referenced files.

## Tool requirements
Claude must be able to inspect user-provided files and open every source URL it cites. If browsing is unavailable, disclose the limitation and do not label sources verified.
