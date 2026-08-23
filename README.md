# SkillLens

SkillLens is a local-first, read-only inventory of installed coding-agent skills. It scans Codex, Claude, and Antigravity profile directories without uploading data or printing session bodies.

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
│ SkillLens · local scan                                   │
╰──────────────────────────────────────────────────────────╯

SUMMARY
┌──────────────────┬───────┐
│ Metric           │ Value │
├──────────────────┼───────┤
│ Profiles         │ 3     │
│ Installed skills │ 42    │
│ Observed calls   │ 18    │
│ Observed skills  │ 7     │
│ Shared locations │ 4     │
│ Duplicates       │ 5     │
│ Warnings         │ 0     │
└──────────────────┴───────┘

PROFILES
┌────────┬─────────┬────────┬───────┬──────────┐
│ Agent  │ Profile │ Skills │ Calls │ Observed │
├────────┼─────────┼────────┼───────┼──────────┤
│ claude │ default │ 20     │ 18    │ 7        │
│ codex  │ default │ 22     │ 0     │ 0        │
└────────┴─────────┴────────┴───────┴──────────┘

TOP OBSERVED SKILLS
┌───┬──────────────────────┬───────┬────────────┐
│ # │ Skill                │ Calls │ Confidence │
├───┼──────────────────────┼───────┼────────────┤
│ 1 │ code-review          │ 8     │ MEDIUM     │
│ 2 │ docs                 │ 5     │ HIGH       │
└───┴──────────────────────┴───────┴────────────┘

UNOBSERVED
  35 skill(s) have no defensible usage evidence.

DUPLICATES
  same-name · docs · 2 locations

DIAGNOSTICS
  ✓ No warnings
```

The key distinction is `Never observed (insufficient evidence)`: it means SkillLens found an installation but could not prove a historical invocation. It does not claim that the skill was never used.

For automation, `--json` returns the same information as structured data. The main fields are:

- `profiles`: detected agent/profile roots and platform information.
- `installations`: skill names, locations, versions, metadata, and content hashes.
- `usage`: explicit evidence records with timestamp, source, confidence, agent, and profile.
- `summaries` / `installation_summaries`: aggregate and per-location usage status.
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

The default console scan is intentionally concise: it shows a summary card, profile comparison, the top observed skills, an unobserved count, duplicate groups, and diagnostics. Use `skilllens skills` when you need the complete installation list.

## Commands

```text
skilllens scan --all
skilllens scan --agent codex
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

`skilllens profiles` includes installed-skill and observed-usage comparison by agent/profile. Version 0.1 inventories `SKILL.md` installations and content hashes, and records only explicit skill events or slash commands from supported history files. Missing or ambiguous history remains `Never observed (insufficient evidence)`.

See [docs/format-notes.md](docs/format-notes.md) for supported local formats and [docs/threat-model.md](docs/threat-model.md) for privacy boundaries.

## Test

```bash
python -m unittest discover -v
```

The CI workflow also builds a dependency-free wheel for Python 3.10 through 3.13. The current public tool can run directly from GitHub:

```bash
uvx --from git+https://github.com/WisChang005/ai-skilllens@main skilllens scan --all --redact-paths
```
