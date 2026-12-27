# bogota-pop

[English](README.md)

Estimaciones abiertas y reproducibles de la población de cada lote catastral de Bogotá D.C., publicadas por manzana y por hexágono (H3).

> Primera estimación, v0.1.0: [cómo funciona](docs/methods/population.md#español) y [qué tan buena es](docs/validation.md#español). Ver también el [plan](docs/plan.md), las [decisiones](docs/decisions/) y el [glosario](docs/glossary.md).

## Instalación

Requiere [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/gregmaya/bogota-pop.git
cd bogota-pop
uv sync
uv run pre-commit install   # una vez por copia
uv run bogota-pop --help
uv run snakemake -s pipeline/Snakefile -c1   # corre todo el proceso (descarga los datos)
```

La tabla de calles necesita además `../bogota-syntax` con sus redes construidas (ver `config/model.yaml`).

Código: MIT ([LICENSE](LICENSE)). Datos: CC BY 4.0 ([DATA_LICENSE](DATA_LICENSE)). Cómo citar: [CITATION.cff](CITATION.cff).
