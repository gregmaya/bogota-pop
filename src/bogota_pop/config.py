"""Paths and settings shared by the model stages. Paths are relative to the repo root."""

from functools import cache
from pathlib import Path

import yaml

INTERIM = Path("data/interim")
PROCESSED = Path("data/processed")


@cache
def model_config(path: Path = Path("config/model.yaml")) -> dict:
    """Return config/model.yaml."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def source_file(source_id: str) -> Path:
    """Path of a source's ingested file, using the vigencia in sources.yaml."""
    from bogota_pop.ingest.core import interim_path
    from bogota_pop.ingest.sources import get_source, load_sources

    return interim_path(get_source(source_id, load_sources()))


def out_dir(year: int | None = None) -> Path:
    """``data/processed/{year}``: aggregates that may be shared."""
    return PROCESSED / str(year or model_config()["anio_estimado"])


def private_dir(year: int | None = None) -> Path:
    """Lot-level outputs. Never published (ADR-0006)."""
    return out_dir(year) / "privado"
