# Gemini Adapter

## Gemini CLI
Gemini CLI supports Agent Skills and recognizes the interoperable .agents/skills path.

1. Open the SoloForge AI repository in Gemini CLI.
2. Confirm .agents/skills/reframe/SKILL.md exists.
3. Use /skills list to confirm discovery.
4. Invoke /reframe followed by the problem description, or allow the CLI to activate the Skill when relevant.
5. If it does not appear, use the CLI's supported skills reload or refresh command.

## Gemini Enterprise app (web/mobile)
Do not assume the Gemini Enterprise chat application automatically reads a private GitHub repository or supports the Agent Skills filesystem standard.

Zero-cost fallback:
1. Open the canonical .agents/skills/reframe/SKILL.md in GitHub.
2. Attach the file to the Gemini conversation if file attachment is available, or paste its complete contents into the prompt.
3. Send /reframe — [describe the problem].
4. Instruct Gemini to follow the attached Skill and verify every cited source by opening it.

If the Enterprise app offers an administrator-approved Gem or reusable-instructions feature, the Skill may be placed there according to that feature's supported limits. Do not assume the feature is enabled.

## Tool requirements
Gemini needs access to the original user material and a browsing/search tool that can open each cited URL. If it cannot open sources, it must disclose the limitation and must not claim source verification.
