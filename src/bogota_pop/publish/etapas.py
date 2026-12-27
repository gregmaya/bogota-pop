"""Map layers for bogota-atlas: one PMTiles per layer plus etapas.json (ADR-0013).

Privacy is enforced here, in code: lot and building layers cannot be public, estimates resting
on fewer than the minimum number of homes are blanked, and estimates are rounded.
"""

import copy
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import yaml

from bogota_pop.config import PROCESSED, model_config, source_file
from bogota_pop.harmonise.bloques import zona_control

ETAPAS_YAML = Path("config/etapas.yaml")
OUT = PROCESSED / "etapas"
PRIVADOS = {"lote", "construccion"}
TEXTOS = ("title", "description", "method", "review", "unit")
AREA_MIN_HA = 0.05  # density over a sliver of land means nothing


class PrivacyError(ValueError):
    """A layer would give away lot-level information."""


def revisar(layer: dict) -> None:
    """Stop on a privacy slip or a missing translation."""
    if layer["level"] in PRIVADOS and layer.get("public", True):
        raise PrivacyError(f"{layer['id']}: level {layer['level']} cannot be public (ADR-0006)")
    if any(s in c.lower() for c in layer["fields"] for s in ("lot", "chip", "barman")):
        raise PrivacyError(f"{layer['id']}: a lot field in a public layer")
    for k in TEXTOS:
        for lang in ("es", "en"):
            if not str(layer.get(k, {}).get(lang, "")).strip():
                raise ValueError(f"{layer['id']}: {k}.{lang} is missing")


def proteger(df: pd.DataFrame, viviendas: pd.Series, campos: list[str]) -> pd.DataFrame:
    """Blank estimates resting on too few homes; round the rest.

    A place with no homes and nobody keeps its zero: that gives nobody away.
    """
    cfg = model_config()["privacidad"]
    out = df.copy()
    pocas = viviendas.lt(cfg["viviendas_minimas"]) & df[campos].max(axis=1).gt(0)
    for c in campos:
        r = (out[c] / cfg["redondeo"]).round() * cfg["redondeo"]
        out[c] = r.mask(pocas)
    return out


def cortes(v: pd.Series, clases: int) -> list[float]:
    """Class starts: zero apart, then equal counts of the positive values."""
    pos = v[v > 0].to_numpy(float)
    q = np.quantile(pos, np.arange(clases - 1) / (clases - 1))
    return sorted({0.0, *(float(np.ceil(x)) for x in q)})


def _tipo(s: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(s):
        return "boolean"
    return "number" if pd.api.types.is_numeric_dtype(s) else "string"


def _entrada(layer: dict, year: int | None):
    """Read a layer's table with its geometry, in EPSG:9377."""
    import geopandas as gpd

    kind = layer["filter"]
    if kind == "calles":
        t = pd.read_parquet(layer["input"])
        red = gpd.read_parquet(model_config()["calles"]["red"], columns=["segment_id", "geometry"])
        return red.merge(t[t["urbano"]], on="segment_id")
    if kind == "zonas":
        t = pd.read_parquet(layer["input"])
        upz = gpd.read_parquet(source_file("sdp_upz"))
        upz["zona"] = zona_control(upz["CODIGO_UPZ"])
        upz["nombre"] = upz["NOMBRE"].str.title()
        g = upz.dissolve("zona", aggfunc={"nombre": " + ".join}).reset_index()
        return g.merge(t[t["anio"].eq(year)], on="zona")
    a = gpd.read_parquet(layer["input"])
    if kind == "censo":
        a = a[a["TP27_PERSO"].notna()].copy()
        ha = a.area / 10_000
        a["densidad_2018"] = (a["TP27_PERSO"] / ha).where(ha >= AREA_MIN_HA).round()
    return a


def _versiones(layer: dict, versions: dict) -> list[tuple[dict, None]]:
    """One layer per version of the 2026 split, each named for what it is."""
    out = []
    for v in layer["versions"]:
        c, cfg = copy.deepcopy(layer), versions[v]
        c["id"] += cfg["suffix"]
        c["public"] = cfg.get("public", True)
        c["title"] = {k: t.format(version=cfg["title"][k]) for k, t in c["title"].items()}
        c["method"] = {k: f"{cfg['note'][k].strip()} {t.strip()}" for k, t in c["method"].items()}
        c["values"] = {k: col.format(v=cfg["column"]) for k, col in c["values"].items()}
        out.append((c, None))
    return out


def _expandir(layer: dict, versions: dict) -> list[tuple[dict, int | None]]:
    """A layer with ``years`` becomes one per year; one with ``versions``, one per version."""
    if "versions" in layer:
        return _versiones(layer, versions)
    if "years" not in layer:
        return [(layer, layer.get("year"))]
    out = []
    for y in layer["years"]:
        c = copy.deepcopy(layer)
        c["id"] = f"{layer['id']}_{y}"
        c["title"] = {k: v.format(year=y) for k, v in layer["title"].items()}
        c["period"] = {"start": y, "end": y}
        c["parameter"] = {"label": {"es": "Año", "en": "Year"}, "value": y}
        if y == model_config()["anio_censo"]:
            # The base year has no projection error to show.
            c.pop("range")
            c["values"] = {k: v for k, v in c["values"].items() if k not in ("bajo", "alto")}
        out.append((c, y))
    return out


def capa(layer: dict, year: int | None, cfg: dict) -> tuple[dict, gpd.GeoDataFrame]:
    """The etapas.json entry of one layer, and the table behind its tiles."""
    from bogota_pop.ingest.sources import load_sources

    values = layer["values"]
    gdf = _entrada(layer, year)
    ids = ["segment_id"] if layer["level"] == "segmento" else []
    datos = gdf[ids + list(values.values()) + ["geometry"]].rename(
        columns={c: k for k, c in values.items()}
    )
    numeros = [k for k in values if pd.api.types.is_numeric_dtype(datos[k])]
    if "privacy" in layer:
        datos = proteger(datos, gdf[layer["privacy"]].fillna(0), numeros)
    datos[numeros] = datos[numeros].round()
    fields = [*ids, *values]
    entry = {
        **{k: layer[k] for k in ("id", "title", "description", "review", "unit", "level", "plain")},
        "method": {
            lang: " ".join(
                part[lang].strip() for part in (layer["method"], layer.get("method_extra")) if part
            )
            for lang in ("es", "en")
        },
        "group": "poblacion",
        "stage": "model",
        "sources": layer["sources"],
        "input": layer["input"],
        "public": layer.get("public", True),
        "fields": fields,
        "status": layer["status"],
        "period": layer["period"],
        "minzoom": layer["minzoom"],
        "maxzoom": layer["maxzoom"],
        "file": f"{layer.get('tiles', layer['id'])}.pmtiles",
        "geometry": "line" if layer["level"] == "segmento" else "polygon",
    }
    for k in ("range", "series", "parameter", "network_version"):
        if k in layer:
            entry[k] = layer[k]
    if "tiles" in layer:
        entry["source_layer"] = layer["tiles"]
    revisar(entry)
    valor = datos[layer["style_field"]].dropna()
    # Years of one series share their classes, so a colour means the same in every year.
    todos = valor
    if year is not None:
        t = pd.read_parquet(layer["input"])
        todos = t.loc[
            t["anio"].isin(layer.get("years", [year])), values[layer["style_field"]]
        ].dropna()
    entry["style"] = {
        "field": layer["style_field"],
        "kind": "sequential",
        "breaks": layer.get("breaks") or cortes(todos, cfg["colour_classes"]),
        "breaks_method": "quantile",
    }
    entry["distribution"] = {
        "percentiles": [round(float(q), 1) for q in np.quantile(valor, np.linspace(0, 1, 21))]
    }
    entry["field_types"] = {f: _tipo(datos[f]) for f in fields}
    entry["bounds"] = [round(float(b), 5) for b in datos.to_crs(4326).total_bounds]
    vig = load_sources()
    entry["vigencia"] = {s: vig[s].vigencia for s in layer["sources"]}
    entry["attribution"] = "; ".join(cfg["attribution"][c] for c in layer["credit"])
    return entry, datos


def juntar(partes: list[tuple[dict, gpd.GeoDataFrame]]) -> gpd.GeoDataFrame:
    """One table for the layers of one file. They must be public and have the same shapes."""
    if len(partes) > 1 and not all(e["public"] for e, _ in partes):
        raise ValueError("a layer that is not public cannot share a file")
    todo = partes[0][1]
    for e, g in partes[1:]:
        if not (g.index.equals(todo.index) and g.geometry.geom_equals(todo.geometry).all()):
            raise ValueError(f"{e['id']}: its shapes differ from the rest of the file")
        nuevas = g.drop(columns=["geometry", "segment_id"], errors="ignore")
        if set(nuevas) & set(todo):
            raise ValueError(f"{e['id']}: repeats a field of the file")
        todo = todo.join(nuevas)
    return todo


def _trabajo(args) -> list[dict]:
    """Write one tile file; return the entries of its layers."""
    import pyogrio

    capas, cfg, out = args
    partes = [capa(c, y, cfg) for c, y in capas]
    e = partes[0][0]
    path = out / e["file"]
    path.unlink(missing_ok=True)
    pyogrio.write_dataframe(
        juntar(partes).to_crs(3857),
        path,
        driver="PMTiles",
        layer=path.stem,
        dataset_options={
            "MINZOOM": e["minzoom"], "MAXZOOM": e["maxzoom"], "MAX_SIZE": 4_000_000,
        },
    )  # fmt: skip
    return [entry for entry, _ in partes]


def run(out: Path = OUT, workers: int = 4) -> dict:
    """Build every layer in config/etapas.yaml and write etapas.json."""
    from concurrent.futures import ProcessPoolExecutor

    cfg = yaml.safe_load(ETAPAS_YAML.read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    archivos: dict[str, list] = {}
    orden = []
    for layer in cfg["layers"]:
        for c, y in _expandir(layer, cfg["versions"]):
            archivos.setdefault(c.get("tiles", c["id"]), []).append((c, y))
            orden.append(c["id"])
    with ProcessPoolExecutor(workers) as pool:
        hechas = list(pool.map(_trabajo, [(capas, cfg, out) for capas in archivos.values()]))
    por_id = {e["id"]: e for grupo in hechas for e in grupo}
    entries = [por_id[i] for i in orden]
    for viejo in out.glob("*.pmtiles"):
        if viejo.stem not in archivos:
            viejo.unlink()
    commit = subprocess.run(
        ["git", "rev-parse", "--short=7", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    doc = {
        "schema_version": cfg["schema_version"],
        "producer": cfg["producer"],
        "created": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commit": commit,
        "layers": entries,
    }
    (out / "etapas.json").write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    return {f"{a}.pmtiles": (out / f"{a}.pmtiles").stat().st_size for a in archivos}
