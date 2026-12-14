# See AGENTS.md

All conventions for this repo (code-change workflow, test layers, style) live
in [AGENTS.md](AGENTS.md). Tasks are tracked in the HQ repo,
`~/dev/projs/github-hassan91199/hq/docs/projects/deskpilot.md`, not in ClickUp.
AGENTS.md is kept
agent-agnostic on purpose (Claude Code, OpenCode, Codex, or anything else
should be able to pick this project up from that one file). Nothing
Claude-specific belongs in this file; it exists only because Claude Code
looks for `CLAUDE.md` by name.
