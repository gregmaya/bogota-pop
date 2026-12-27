# bogota-pop

[Español](README.es.md)

Open, reproducible population estimates for every cadastral lot in Bogotá D.C., published at block (manzana) and H3 level.

> First estimate, v0.1.0: [how it works](docs/methods/population.md) and [how good it is](docs/validation.md). See also [docs/plan.md](docs/plan.md), [docs/decisions/](docs/decisions/) and the [glossary · glosario](docs/glossary.md).

## Development setup

Requires [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/gregmaya/bogota-pop.git
cd bogota-pop
uv sync
uv run pre-commit install   # once per clone
uv run bogota-pop --help
uv run snakemake -s pipeline/Snakefile -c1   # run the whole pipeline (downloads the data)
```

The street table also needs `../bogota-syntax` with its networks built, and the lot-to-street links of `../bogota-landuse` (see `config/model.yaml`).

Code: MIT ([LICENSE](LICENSE)). Data outputs: CC BY 4.0 ([DATA_LICENSE](DATA_LICENSE)). How to cite: [CITATION.cff](CITATION.cff).
