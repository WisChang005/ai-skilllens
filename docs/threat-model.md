# Privacy and safety threat model

## Assets

- Prompts and session transcripts
- Source code and repository paths
- API keys, tokens, and other secrets stored near agent data
- Company profile names and installed skill metadata

## Trust boundaries

SkillLens runs locally with the same filesystem permissions as the user. Agent directories are untrusted input. The JSON and CSV exports are user-controlled output that may be shared outside the machine.

## Controls in v0.1

- Read-only scan; no deletion, mutation, daemon, telemetry, or network client.
- Reads `SKILL.md` metadata and hashes, not complete session bodies for output.
- Usage parsing keeps only timestamp, skill name, session identifier, source, agent, profile, and confidence.
- `--redact-paths` replaces user-home paths in reports.
- Missing evidence is never converted into a zero-confidence claim of non-use.
- Malformed and unknown-schema records are isolated as diagnostics.

## Known limitations

- A user can intentionally place misleading metadata in a skill or history file.
- A redacted report can still reveal skill names, profile names, timestamps, and counts.
- Paths outside the configured home are represented as `<redacted>` when redaction is enabled.

Future remote dashboards, telemetry, or cost analysis require a new threat-model review and explicit opt-in.
