# CLAUDE.md — bogota-pop

Open, reproducible model of resident population for Bogotá D.C. Population is estimated per cadastral lot, refreshed once per cadastral vigencia, and published at block (manzana) and H3 level.

The full plan lives in `docs/plan.md`. Decisions live in `docs/decisions/` as ADRs. Read both before starting a new phase or changing anything structural.

## Current status

- Phase: **2, MVP estimate** (update this line when a phase closes). `v0.1.0` covers blocks, zones and street segments; H3 and the review against satellite images are pending. Phase 0 closed 2026-11-15, tagged `v0.0.1`.
- Work is tracked in GitHub milestones (one per phase) and issues #1–#11; each issue's checklist mirrors the phase tasks in `docs/plan.md`. Tick both when a step is done.
- Open decision: which 2026 version the atlas shows first (ADR-0014). Both are published, official by default

## Method in one paragraph

CNPV 2018 population per block (DANE MGN integrado) is distributed to cadastral lots (UAECD) using residential weight. PH lots use their count of residential units. NPH lots use residential built area. The result is then scaled so that every UPZ/UPL matches the DANE–SDP post-COVID projection for the target year. From v1.0 the model switches to the housing-unit method: units per lot × occupancy × persons per household, still controlled to the same projections.

## Stack

- Python only (ADR-0003). Environment managed with **uv**: `pyproject.toml` + `uv.lock`, both committed. Add dependencies with `uv add`, never with plain `pip install`. GDAL comes bundled in the pyogrio/shapely wheels; don't add a system GDAL dependency without asking.
- geopandas, shapely 2, pyogrio, DuckDB with the spatial extension, tobler, h3-py.
- Orchestration: **Snakemake** (ADR-0010). The DAG is `pipeline/Snakefile`; each rule calls one `bogota-pop` command and lists its stage's source files as inputs. Logic goes in `src/`, never in the Snakefile.
- Quality: ruff, pytest, pre-commit, GitHub Actions.

## Commands

```bash
uv sync                       # create/refresh .venv from uv.lock
uv run pre-commit install     # once per clone: ruff + file checks run on every commit
uv run bogota-pop ingest      # download sources, verify checksums, write data/raw and data/interim
uv run bogota-pop model       # run the population estimate
uv run bogota-pop validate    # back-cast and survey checks, write the scorecard
uv run bogota-pop publish     # aggregate to block/H3, apply privacy rules, write GeoParquet + PMTiles
uv run snakemake -s pipeline/Snakefile -c1   # run the whole pipeline; re-runs only what changed
uv run snakemake -s pipeline/Snakefile -n    # dry run: what would run, and why
uv run snakemake -s pipeline/Snakefile -c1 --config offline=1   # wiring only, no downloads (what CI runs)
uv run bogota-pop ingest <source_id>        # one source; --force to re-download, --strict to require a pin
uv run pytest                 # tests; the integration test runs on a single UPZ sample
uv run ruff check . && uv run ruff format .
```

Update this block when the real commands differ.

## Repository layout

- `config/sources.yaml`: every dataset with URL, vigencia, licence and checksum. A new source gets added here first.
- `config/model.yaml`: weights, thresholds, control year. No magic numbers in code.
- `src/bogota_pop/{ingest,harmonise,model,validate,publish}/`: one module per stage.
- `pipeline/`: the DAG. Stages only run through it or through the CLI.
- `notebooks/`: exploration only. Never a pipeline step, and nothing in `src/` imports from it.
- `docs/methods/`: methods site. `docs/decisions/`: ADRs.
- `data/`: git-ignored (`raw/`, `interim/`, `processed/`).

## Hard rules

1. **Never commit data.** Nothing under `data/` goes into git. Downloads are recorded in `manifest.json` (URL, vigencia, download date, SHA-256).
2. **Lot-level outputs stay private** (ADR-0006). Only block and H3 aggregates go into public releases, public tiles or the docs. A layer at lot level, such as residential weights or per-lot estimates, is local only. When unsure about a layer, treat it as private.
3. **One control total:** DANE–SDP post-COVID projections (ADR-0008). Don't mix in EM 2025 or Encuesta de Movilidad totals as controls; they are validation sources only.
4. **CRS:** everything internal is MAGNA-SIRGAS Origen Nacional, EPSG:9377. Reproject at ingest, never later.
5. **Format:** GeoParquet internally. GeoPackage and CSV only as publication extras.
6. **No invented numbers.** Every figure in the README, methods site or changelog is produced by code in the repo. If a number isn't computed yet, write a TODO, not an estimate.
7. **Match blocks by geometry, not by code.** MGN and UAECD block codes differ. Every unmatched block is logged.
8. **CI never downloads full datasets.** Tests use the small fixtures in `tests/fixtures/`.

## Conventions

- Code, comments, commit messages and ADRs in English. Everything read on GitHub (issues, PRs, milestones, labels, release notes) in English **and** Spanish, titles as `English · Español` (ADR-0011). README and methods pages bilingual (`README.md`, `README.es.md`).
- Spell out every acronym the first time it appears in an issue, PR or release note, with the short form in brackets. Expansions come from `docs/glossary.md`; never guess one. A new acronym means a new glossary row.
- Data stays in Spanish. Source field names are kept exactly as published at every stage (`TP27_PERSO`, `DATO_ANM`, `CODMANPRE`), never translated. Columns the model creates are named in Spanish snake_case (`peso_residencial`, `poblacion_estimada`). All fields are documented in the data dictionary. Python identifiers, code comments and docstrings stay in English.
- Type hints on public functions. Short docstrings that say what a function expects and returns, including CRS and units.
- Each pipeline stage gets review layers for the viewer's "Etapas" mode, listed in `config/etapas.yaml` (ADR-0013). Block and H3 layers may be published as dev pre-releases (`dev-YYYY-MM-DD`). Lot-level layers stay in `data/processed/etapas/`.
- Releases are tagged by cadastral vigencia (`v2026.1`). Every release gets a `CHANGELOG.md` entry covering data, method and results.

## How to work with me (Gregorio)

- Make small, reversible choices yourself and say afterwards what you chose and why. Talk a decision through first only when it changes the goal, the method or the published results, or is hard to undo.
- Carry on from one step to the next on a new branch, committing and pushing as you go. Still ask before merging to `main`, publishing or deleting anything.
- A new structural decision becomes a new ADR (`docs/decisions/NNNN-short-title.md`, copied from `docs/decisions/template.md`, and listed in `docs/decisions/README.md`).
- When scope or order changes, update `docs/plan.md` in the same PR.
- Prefer small PRs, one per task from the phase checklist.
- Prose in docs: direct, specific, varied sentence length, no filler intros or recap endings.

## Companion repo

The web viewer lives in `gregmaya/bogota-atlas` (formerly `bogota-pop-viewer`; local clone: `../bogota-atlas`). It also shows layers from `gregmaya/bogota-syntax`. It only consumes files this repo publishes (PMTiles, `etapas.json` and UPZ/UPL summary JSON attached to Releases). Don't add viewer code here, and keep the published file names and schemas stable. Changing them is a breaking change and needs a note in the changelog.

How the two repos move together (ADR-0013):

- **This repo owns the layer list.** `config/etapas.yaml` says which review layers exist, with bilingual `{es, en}` title, description, method and review text, a `group` (`poblacion`, `red_vial`, `context`), level, public or not, fields and a style hint. The pipeline writes one PMTiles per layer plus `etapas.json` into `data/processed/etapas/`.
- **The viewer draws whatever `etapas.json` lists**, with no per-layer code. Adding a layer here needs no viewer change; a new `style.kind` does, and is agreed in both repos first.
- **Every new source or stage gets its review layer** in `etapas.yaml` in the same PR. The "check on arrival" questions become its `review` text.
- **Privacy:** `lote` and `construccion` layers are always `public: false` (checked in code). The viewer reads them only in local dev mode from `../bogota-pop/data/processed/etapas/`.
- **One session per repo.** A session here never edits the viewer repo, and the other way round. A need from the other side becomes a note to Gregorio or a cross-linked issue (`gregmaya/bogota-pop#N`). The kickoff prompt for the viewer is `docs/companion/viewer-kickoff.md`.
