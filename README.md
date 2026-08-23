# SkillLens

SkillLens is a local-first, read-only inventory of installed coding-agent skills. It scans Codex, Claude, and Antigravity profile directories without uploading data or printing session bodies.

## Run

```bash
uvx --from . skilllens scan --all
python -m skilllens scan --json --redact-paths
```

The package has no runtime dependencies, so it can also be installed with `pip install .` or run from a Git revision with `uvx`.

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
