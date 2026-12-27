"""Residents per street segment: the table other projects join by ``segment_id``.

Each lot's people go to the streets it faces, with the shares bogota-landuse uses for floor
area (ADR-0017). Shapes without shares there, such as a census block with people but no
cadastral lot, use a simpler rule: small ones go whole to the nearest segment, and large ones
are shared among the streets along their edge, by length.

Writes data/processed/{year}/segments_pop.parquet and segments_pop.json (data dictionary).
"""

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from bogota_pop.config import model_config, out_dir, private_dir
from bogota_pop.harmonise.bloques import OUT as HARM
from bogota_pop.model import rangos

log = logging.getLogger(__name__)


def reparto_a_calles(formas, calles, *, paso: float, grande: float, max_m: float) -> pd.DataFrame:
    """Which segments each shape faces, and with what share.

    ``formas``: polygons indexed by id; ``calles``: lines with ``segment_id``; same CRS, metres.
    Returns id, segment_id, parte; shares add to 1 per id. Shapes with no street within
    ``max_m`` are left out.
    """
    import shapely

    lineas = calles.geometry.to_numpy()
    tree = shapely.STRtree(lineas)
    geom = formas.to_numpy()
    n_pts = np.where(
        shapely.area(geom) >= grande, np.maximum(4, shapely.length(geom) // paso), 1
    ).astype(int)
    dueno = np.repeat(np.arange(len(geom)), n_pts)
    pos = (np.arange(len(dueno)) - np.repeat(np.cumsum(n_pts) - n_pts, n_pts)) / n_pts[dueno]
    pts = shapely.point_on_surface(geom)[dueno]
    borde = n_pts[dueno] > 1
    anillo = shapely.get_exterior_ring(_mayor(geom))
    pts[borde] = shapely.line_interpolate_point(anillo[dueno[borde]], pos[borde], normalized=True)
    (i, j), d = tree.query_nearest(pts, max_distance=max_m, return_distance=True, all_matches=False)
    t = pd.DataFrame({"i": dueno[i], "segment_id": calles["segment_id"].to_numpy()[j], "d": d})
    # Edge points facing the inside of the block look past other lots at a street the lot does
    # not touch: keep those at most 15 m further than the lot's closest point.
    t = t[t["d"] <= t.groupby("i")["d"].transform("min") + 15]
    t = t.groupby(["i", "segment_id"]).size().rename("n").reset_index()
    t["parte"] = t["n"] / t.groupby("i")["n"].transform("sum")
    t["id"] = formas.index.to_numpy()[t["i"]]
    return t[["id", "segment_id", "parte"]]


def con_enlaces(formas, calles, enlaces: pd.DataFrame, **regla) -> pd.DataFrame:
    """Shares from the shared links; shapes without any there use ``reparto_a_calles``.

    ``enlaces``: LOTCODIGO, segment_id, share, adding to 1 per lot. Same result columns as
    ``reparto_a_calles``.
    """
    e = enlaces.rename(columns={"LOTCODIGO": "id", "share": "parte"})
    e = e.loc[e["id"].isin(formas.index), ["id", "segment_id", "parte"]]
    desconocidas = set(e["segment_id"]) - set(calles["segment_id"])
    if desconocidas:
        raise ValueError(f"links to {len(desconocidas)} streets that are not in the network")
    if not np.allclose(e.groupby("id")["parte"].sum(), 1):
        raise ValueError("the shares of some lot do not add to 1")
    resto = formas[~formas.index.isin(e["id"])]
    log.info("%d shapes with shared links, %d with the simple rule", e["id"].nunique(), len(resto))
    if resto.empty:
        return e.reset_index(drop=True)
    return pd.concat([e, reparto_a_calles(resto, calles, **regla)], ignore_index=True)


def _mayor(geom):
    """Largest part of each polygon or multipolygon."""
    import shapely

    out = geom.copy()
    multi = np.flatnonzero(shapely.get_num_geometries(geom) > 1)
    for k in multi:
        parts = shapely.get_parts(geom[k])
        out[k] = parts[np.argmax(shapely.area(parts))]
    simple = shapely.get_type_id(out) == 6
    out[simple] = shapely.get_geometry(out[simple], 0)
    return out


def run() -> dict:
    """Build the segment table; return the checks."""
    import geopandas as gpd

    cfg = model_config()
    c, hoy = cfg["calles"], cfg["anio_estimado"]
    out = out_dir(hoy)
    medidas = ["personas_2018", f"personas_{hoy}", f"personas_{hoy}_viv",
               "viviendas_2018", f"viviendas_{hoy}"]  # fmt: skip
    # Same split of the 2018 guess made without seeing block counts, for tests by street.
    todas = [*medidas, "personas_2018_oculta"]
    lot = pd.read_parquet(private_dir(hoy) / "lotes.parquet")
    a = gpd.read_parquet(out / "manzanas.parquet").set_index("area_id")
    a = a.rename(columns={"TP27_PERSO": "personas_2018", "TVIVIENDA": "viviendas_2018"})
    a[todas] = a[todas].fillna(0)

    # What the lots hold, plus blocks whose people have no lot.
    resto = a[todas] - lot.groupby("area_id")[todas].sum().reindex(a.index).fillna(0)
    resto = resto[resto.gt(0.01).any(axis=1)].clip(lower=0)
    vivos = lot[lot[todas].gt(0).any(axis=1)].set_index("LOTCODIGO")
    geo = gpd.read_parquet(HARM / "lotes.parquet", columns=["LOTCODIGO", "geometry"])
    geo = geo.set_index("LOTCODIGO").geometry.reindex(vivos.index)
    formas = pd.concat([geo, a.geometry.reindex(resto.index)])
    valores = pd.concat([vivos[[*todas, "area_id"]], resto.assign(area_id=resto.index)])

    calles = gpd.read_parquet(c["red"], columns=["segment_id", "length_m", "geometry"])
    regla = {
        "paso": c["paso_borde_m"],
        "grande": c["lote_grande_m2"],
        "max_m": c["distancia_max_m"],
    }
    if c["enlaces"]:
        enlaces = pd.read_parquet(c["enlaces"], columns=["LOTCODIGO", "segment_id", "share"])
        r = con_enlaces(formas, calles, enlaces, **regla)
    else:
        r = reparto_a_calles(formas, calles, **regla)
    v = valores.loc[r["id"]]
    piezas = v[todas].mul(r["parte"].to_numpy(), axis=0).reset_index(drop=True)
    piezas["segment_id"] = r["segment_id"].to_numpy()
    piezas["zona"] = v["area_id"].map(a["zona"]).to_numpy()
    # Which streets each block's people live on. Private: it stays with the lot tables.
    piezas["area_id"] = v["area_id"].to_numpy()
    por_manzana = piezas.groupby(["area_id", "segment_id"], as_index=False)["personas_2018"].sum()
    por_manzana[por_manzana["personas_2018"].gt(0)].to_parquet(
        private_dir(hoy) / "manzana_calle.parquet", index=False
    )
    t = piezas.groupby("segment_id")[todas].sum()
    zona = (
        piezas.groupby(["segment_id", "zona"])[f"personas_{hoy}"].sum()
        .reset_index().sort_values(f"personas_{hoy}").groupby("segment_id")["zona"].last()
    )  # fmt: skip

    prueba = t[["personas_2018", "personas_2018_oculta"]].reset_index()
    prueba.to_parquet(out / "prueba_calles.parquet", index=False)
    t = t[medidas]

    v3 = pd.read_parquet(c["ids_v3"], columns=["segment_id", "urbano"])
    urb = v3.loc[v3["urbano"], "segment_id"]
    t = calles.drop(columns="geometry").merge(t, on="segment_id", how="left")
    t[medidas] = t[medidas].fillna(0)  # a street nobody lives on is a real zero
    faltan = urb[~urb.isin(t["segment_id"])]
    t = pd.concat([t, pd.DataFrame({"segment_id": faltan})], ignore_index=True)
    t.insert(1, "network_version", c["version"])
    t["zona"] = t["segment_id"].map(zona)
    t["urbano"] = t["segment_id"].isin(urb)

    # Ranges: 2018 splits a known block count; today adds the zone's own error.
    en_zona, en_seccion, err = rangos.leer(out / "rangos.json")
    z = t["zona"]
    anios = hoy - cfg["anio_censo"]
    for m in medidas[:3]:
        est = t[m].fillna(0)
        if m == "personas_2018":
            lo, hi = rangos.combinar(est, *en_seccion.factores(est), 0.0)
        else:
            tot = z.map(a.groupby("zona")[m].sum()).fillna(1000)
            e = err["_viv" if m.endswith("_viv") else ""]
            lo, hi = rangos.combinar(est, *en_zona.factores(est), e.semiancho(tot, anios))
        t[f"{m}_low"] = np.where(t[m].isna(), np.nan, lo)
        t[f"{m}_high"] = np.where(t[m].isna(), np.nan, hi)
    for m in medidas:
        t[f"{m}_status"] = "estimated"
    for m in (f"personas_{hoy}", f"personas_{hoy}_viv"):
        for suf in ("", "_low", "_high"):
            t[f"{m}_100m{suf}"] = t[f"{m}{suf}"] / t["length_m"] * 100
        t[f"{m}_100m_status"] = "estimated"
    minimo = cfg["privacidad"]["viviendas_minimas"]
    casas = t[f"viviendas_{hoy}"].fillna(0)
    t["publicable"] = casas.ge(minimo) | t[f"personas_{hoy}"].eq(0)
    t = t.sort_values("segment_id").reset_index(drop=True)
    t.to_parquet(out / "segments_pop.parquet", index=False)
    (out / "segments_pop.json").write_text(
        json.dumps(diccionario(t.columns, hoy), indent=2, ensure_ascii=False) + "\n"
    )
    checks = {
        "segmentos": len(t),
        "segmentos_urbanos": int(t["urbano"].sum()),
        "urbanos_sin_dato": len(faltan),
        "urbanos_con_residentes": int((t["urbano"] & t[f"personas_{hoy}"].gt(0)).sum()),
        "no_publicables": int((~t["publicable"]).sum()),
        "totales": {
            m: {"antes": round(float(a[m].sum())), "en_calles": round(float(t[m].sum()))}
            for m in medidas
        },
    }
    (out / "informe_calles.json").write_text(json.dumps(checks, indent=2, ensure_ascii=False))
    return checks


TEXTOS = {
    "personas_2018": (
        "Personas que vivían en la calle, 2018",
        "People living on the street, 2018",
        "Conteo del censo por manzana, repartido entre las calles según las viviendas.",
        "Census count per block, shared among its streets by where the homes are.",
    ),
    "personas_{hoy}": (
        "Personas que viven en la calle, {hoy} (zonas según proyección oficial)",
        "People living on the street, {hoy} (zones follow the official projection)",
        "Cada zona suma lo que dice la proyección oficial del DANE y la SDP.",
        "Every zone adds up to the official DANE and SDP projection.",
    ),
    "personas_{hoy}_viv": (
        "Personas que viven en la calle, {hoy} (zonas según viviendas construidas)",
        "People living on the street, {hoy} (zones follow homes built)",
        "Solo el total de la ciudad es oficial; las viviendas construidas deciden el reparto.",
        "Only the city total is official; homes built decide who lives where.",
    ),
    "viviendas_2018": (
        "Viviendas en la calle, 2018",
        "Homes on the street, 2018",
        "Viviendas del censo por manzana, repartidas entre las calles.",
        "Census homes per block, shared among its streets.",
    ),
    "viviendas_{hoy}": (
        "Viviendas en la calle, {hoy}",
        "Homes on the street, {hoy}",
        "Cada zona suma la proyección oficial de viviendas.",
        "Every zone adds up to the official projection of homes.",
    ),
}


def diccionario(columnas, hoy: int) -> dict:
    """Bilingual data dictionary of the segment table."""
    campos: dict[str, dict] = {
        "segment_id": {"es": "Identificador del segmento de calle", "en": "Street segment id"},
        "network_version": {"es": "Versión de la red de calles", "en": "Street network version"},
        "length_m": {"es": "Longitud (m)", "en": "Length (m)"},
        "urbano": {
            "es": "Dentro del perímetro urbano",
            "en": "Inside the urban perimeter",
        },
        "zona": {
            "es": "Zona (UPZ) de la mayoría de sus residentes; 53 reúne 53 y 54",
            "en": "Zone (UPZ) of most of its residents; 53 joins 53 and 54",
        },
        "publicable": {
            "es": "Falso si el dato se apoya en menos de 4 viviendas: no se publica",
            "en": "False if the figure rests on fewer than 4 homes: not for publication",
        },
    }
    for clave, (tes, ten, des, den) in TEXTOS.items():
        k = clave.format(hoy=hoy)
        personas = k.startswith("personas")
        unidad = (
            {"es": "personas", "en": "people"} if personas else {"es": "viviendas", "en": "homes"}
        )
        base = {
            "title": {"es": tes.format(hoy=hoy), "en": ten.format(hoy=hoy)},
            "description": {"es": des, "en": den},
            "unit": unidad,
        }
        campos[k] = base
        if f"{k}_100m" in columnas:
            campos[f"{k}_100m"] = {
                **base,
                "unit": {
                    "es": "personas por cada 100 m de calle",
                    "en": "people per 100 m of street",
                },
            }
    for col in columnas:
        for suf, es, en in (
            (
                "_low",
                "Valor bajo del rango probable (8 de cada 10)",
                "Low end of the likely range (8 in 10)",
            ),
            (
                "_high",
                "Valor alto del rango probable (8 de cada 10)",
                "High end of the likely range (8 in 10)",
            ),
            ("_status", "Cómo se obtuvo el valor", "How the value came to be"),
        ):
            if col.endswith(suf):
                campos[col] = {"es": es, "en": en, "of": col.removesuffix(suf)}
    faltan = set(columnas) - set(campos)
    if faltan:
        raise ValueError(f"columns with no dictionary entry: {sorted(faltan)}")
    return {
        "table": "segments_pop",
        "network_version": model_config()["calles"]["version"],
        "geometry_source": "bogota-syntax network_v2.parquet (same segment_id as v3)",
        "missing": {
            "es": "Vacío significa sin dato; cero significa que nadie vive en esa calle.",
            "en": "Empty means no data; zero means nobody lives on that street.",
        },
        "fields": {k: campos[k] for k in columnas},
    }


def ruta() -> Path:
    """Path of the segment table."""
    return out_dir() / "segments_pop.parquet"
