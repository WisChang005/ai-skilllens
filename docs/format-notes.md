# Local format notes

These notes describe the intentionally narrow evidence contract used by SkillLens 0.1. The scanner reads skill metadata and structured history metadata only; it never exports prompt text or session bodies.

| Agent | Profile roots | Skill marker | Evidence source | Supported evidence |
| --- | --- | --- | --- | --- |
| Codex | `~/.codex`, `~/.codex-*` | `skills/*/SKILL.md` | `history.jsonl` | `skill_name`/skill event, or a `text` value beginning with `/skill-name` |
| Claude | `~/.claude`, `~/.claude-*` | `skills/*/SKILL.md`, `custom-skills/*/SKILL.md` | `history.jsonl` | `skill_name`/skill event, or a `display` value beginning with `/skill-name` |
| Antigravity | `~/.gemini/config`, `~/.gemini/antigravity`, `~/.gemini/antigravity-cli`, `~/.gemini/antigravity-*`, legacy `~/.antigravity-*` and `~/.config/antigravity` | `skills/*/SKILL.md`, `plugins/*/skills/*/SKILL.md` | `history.jsonl` or `history.json` | the same explicit event/command forms, plus `created_at` timestamps |
| OpenCode | `~/.config/opencode` or `$OPENCODE_CONFIG_HOME/opencode` | configured `skills/*/SKILL.md` plus skill directories referenced by explicit SQLite tool metadata | `~/.local/share/opencode/opencode.db` or platform data directory | completed `tool: skill` parts with `state.input.name` and `state.metadata.dir` |

Timestamps may be ISO-8601, Unix seconds, or Unix milliseconds. Unknown schema versions and malformed records become diagnostics. A missing match is reported as `Never observed (insufficient evidence)`, not as `Never used`.

The adapter contract is deliberately conservative. Natural-language prompts, session transcripts, and inferred tool activity are not counted as skill calls until an agent format can prove them. OpenCode is read through SQLite's read-only mode and only the explicit skill tool metadata is retained; prompts, tool output, credentials, and database payloads are not exported. When a physical skill is shared through symlinks, direct usage remains attributed to its invoking profile while peer installations expose `shared_observed_calls` and `shared_from`.
