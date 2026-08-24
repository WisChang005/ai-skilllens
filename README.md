# SkillLens

SkillLens is a local-first, read-only inventory of installed coding-agent skills. It scans Codex, Claude, Antigravity, and OpenCode profile directories without uploading data or printing session bodies.

## Run

```bash
uvx --from git+https://github.com/WisChang005/ai-skilllens@main skilllens scan --all
python -m skilllens scan --json --redact-paths
```

The package has no runtime dependencies, so it can also be installed with `pip install .` or run from a Git revision with `uvx`.

## Usage

Run the safe default scan:

```bash
skilllens scan --all
```

Use `--redact-paths` before sharing output. It keeps paths under the selected home as `~/...` and redacts paths outside it:

```bash
skilllens scan --all --redact-paths
skilllens scan --all --json --redact-paths > report.json
skilllens scan --agent claude --csv claude-report.csv --redact-paths
```

The scan is local-only and read-only. `--offline` documents the no-network requirement and `--no-cache` is accepted for forward compatibility; v0.1 has no network client or cache.

## Expected output

The console report is a compact audit summary. The names and numbers below are illustrative; actual results depend on the agent profiles installed on the machine:

```text
╭──────────────────────────────────────────────────────────╮
│ 🔎 SkillLens · local scan                                │
╰──────────────────────────────────────────────────────────╯

📊 SUMMARY
┌───────────────────┬───────┐
│ Metric            │ Value │
├───────────────────┼───────┤
│ Profiles          │ 3     │
│ Installed records │ 42    │
│ Unique skills     │ 22    │
│ Observed calls    │ 18    │
│ Observed skills   │ 7     │
│ Shared locations  │ 4     │
│ Duplicates        │ 5     │
│ Warnings          │ 0     │
└───────────────────┴───────┘

👥 PROFILES
┌────────┬─────────┬────────┬───────┬──────────┐
│ Agent  │ Profile │ Skills │ Calls │ Observed │
├────────┼─────────┼────────┼───────┼──────────┤
│ claude │ default │ 20     │ 18    │ 7        │
│ codex  │ default │ 22     │ 0     │ 0        │
└────────┴─────────┴────────┴───────┴──────────┘

🏆 TOP OBSERVED SKILLS
┌───┬──────────────────────┬───────┬────────────┐
│ # │ Skill                │ Calls │ Confidence │
├───┼──────────────────────┼───────┼────────────┤
│ 1 │ code-review          │ 8     │ MEDIUM     │
│ 2 │ docs                 │ 5     │ HIGH       │
└───┴──────────────────────┴───────┴────────────┘

💤 UNOBSERVED
  15 skill(s) have no defensible usage evidence.

⚠️  DUPLICATES
  same-name · docs · 2 locations

🩺 DIAGNOSTICS
  ✓ No warnings
```

The key distinction is `Never observed (insufficient evidence)`: it means SkillLens found an installation but could not prove a historical invocation. It does not claim that the skill was never used.

### How to read a scan

| Result | Meaning |
| --- | --- |
| `Profiles` | Agent/profile roots discovered on this machine. A profile can exist even when it has zero installed skills. |
| `Installed records` | Installation records, counted per agent/profile. The same physical skill may appear more than once when several agents expose it. |
| `Observed calls` | Count of defensible evidence records, not a guaranteed total of every real invocation. Natural-language or unrecorded activations are not counted. |
| `Observed skills` | Number of unique installed skill names with at least one evidence record. |
| `Shared locations` | One physical skill exposed through multiple paths, usually by symlink. These are aliases, not cleanup duplicates. |
| `Duplicates` | Different physical installations that may be consolidated. Review the group kind before removing anything; SkillLens never deletes files. |
| `Warnings` | Non-fatal parser or filesystem diagnostics, such as malformed history, unsupported schema, or inaccessible files. |

The profile table separates `Skills` (installed records), `Calls` (evidence records), and `Observed` (unique skills with evidence). A profile can therefore have many installed skills and zero observed calls without implying that all of those skills are unused.

Usage status and confidence mean:

- `Observed`: at least one explicit evidence record matched the installed skill.
- `Observed via shared location`: this profile has no direct event, but the same physical skill has evidence from another profile.
- `Observed recently`: evidence was seen within the `unused --days` window.
- `Not observed in last N days`: the latest evidence is older than the requested window; it is a cleanup candidate, not an automatic deletion recommendation.
- `Never observed (insufficient evidence)`: no reliable evidence was found, so usage is unknown.
- `HIGH`: structured skill invocation event; `MEDIUM`: explicit slash command; `UNKNOWN`: no reliable evidence.

Duplicate groups are classified as:

- `shared-location`: same physical skill reached through multiple agent/profile paths. It appears under `SHARED LOCATIONS`, not `DUPLICATES`.
- `same-name`: different physical installations use the same normalized skill name.
- `same-content`: different physical installations have the same content hash, which may indicate a copy that can drift later.
- `similar-name`: different physical installations have very similar normalized names and should be reviewed manually.

Because evidence is intentionally conservative, `Never observed` and `Not observed in last N days` should be treated as investigation signals. They are not proof that a skill was never used.

For automation, `--json` returns the same information as structured data. The main fields are:

- `profiles`: detected agent/profile roots and platform information.
- `installations`: skill names, locations, versions, metadata, and content hashes.
- `usage`: explicit evidence records with timestamp, source, confidence, agent, and profile.
- `summaries` / `installation_summaries`: aggregate and per-location usage status. Shared installations expose `shared_observed_calls` and `shared_from` so a peer agent's evidence is visible without inflating direct calls.
- `profile_comparison`: installed and observed counts by profile.
- `shared`: the same physical skill exposed through multiple agent/profile symlink paths.
- `duplicates`: same-name, same-content, or similar-name groups.
- `warnings`: malformed, inaccessible, or unsupported history diagnostics.

Inspect profiles and usage evidence:

```bash
skilllens profiles --redact-paths
skilllens skills --agent codex --redact-paths
skilllens skill review --redact-paths
skilllens doctor --redact-paths
```

Find cleanup candidates and duplicate installations. A skill with no defensible history is reported as `Never observed (insufficient evidence)` rather than `Never used`:

```bash
skilllens unused --days 30 --redact-paths
skilllens duplicates --redact-paths
```

`scan --json` includes `profiles`, `installations`, `usage`, aggregate `summaries`, per-installation summaries, `profile_comparison`, `shared`, `duplicates`, and `warnings`. Usage evidence is counted only for explicit structured skill events or slash commands supported by an agent adapter.

The default console scan is intentionally concise: it shows a summary card, profile comparison, the top observed skills, an unobserved count, shared locations, duplicate groups, and diagnostics. Interactive terminals add color; redirected output remains plain text, and `NO_COLOR=1` disables color. Use `skilllens skills` when you need the complete installation list.

## Commands

```text
skilllens scan --all
skilllens scan --agent codex
skilllens scan --agent opencode
skilllens scan --profile company
skilllens skills
skilllens profiles
skilllens unused --days 30
skilllens duplicates
skilllens skill <name>
skilllens doctor
skilllens scan --json
skilllens scan --csv report.csv
skilllens scan --offline --no-cache
```

`skilllens profiles` includes installed-skill and observed-usage comparison by agent/profile. Version 0.1 inventories `SKILL.md` installations and content hashes, and records only explicit skill events or slash commands from supported history files, plus OpenCode's explicit `skill` tool parts in its local SQLite database. Missing or ambiguous history remains `Never observed (insufficient evidence)`.

See [docs/format-notes.md](docs/format-notes.md) for supported local formats and [docs/threat-model.md](docs/threat-model.md) for privacy boundaries.

## Test

```bash
python -m unittest discover -v
```

The CI workflow also builds a dependency-free wheel for Python 3.10 through 3.13. The current public tool can run directly from GitHub:

```bash
uvx --from git+https://github.com/WisChang005/ai-skilllens@main skilllens scan --all --redact-paths
```
