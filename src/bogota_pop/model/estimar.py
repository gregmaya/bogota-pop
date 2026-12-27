"""The estimate: census blocks, brought to today, then shared among lots.

1. 2018. Each census block's people and homes are shared among its lots by the usual people
   per home and per m² (``pesos``). Block totals stay exactly as counted.
2. Today. Homes gained since 2018 add people at the usual rate; homes lost remove them in
   proportion. The result is scaled in two ways (ADR-0014):
   ``personas_{year}``          every zone matches its official projection (ADR-0008);
   ``personas_{year}_viv``      only the city total does; homes built decide the split.
3. Ranges (``rangos``), one per version.

Writes zonas, manzanas (shareable) and lotes (private) to data/processed/{year}/.
"""

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from bogota_pop.config import model_config, out_dir, private_dir, source_file
from bogota_pop.harmonise.bloques import OUT as HARM
from bogota_pop.harmonise.bloques import zona_control
from bogota_pop.model import pesos, rangos

log = logging.getLogger(__name__)


def cargar_zonas() -> dict[str, pd.DataFrame]:
    """Official series per control zone: people, homes, and the older people projection."""
    pob = pd.read_parquet(source_file("dane_sdp_proyecciones_poblacion"))
    pob["zona"] = zona_control(pob["Código UPZ"].astype(int).astype(str))
    viv = pd.read_parquet(source_file("dane_sdp_proyecciones_hogares_viviendas"))
    viv = viv[viv["medida"].eq("viviendas")]
    viv["zona"] = zona_control(viv["Código UPZ"])
    old = pd.read_parquet(source_file("sdp_proyecciones_upz_base2005"))
    old["zona"] = zona_control(old["codigo_upz"])
    return {
        "personas": pob.pivot_table(index="zona", columns="AÑO", values="Total", aggfunc="sum"),
        "viviendas": viv.pivot_table(index="zona", columns="AÑO", values="valor", aggfunc="sum"),
        "vieja": old.pivot_table(index="zona", columns="anio", values="total", aggfunc="sum"),
    }


def no_ubicadas(censo: pd.Series, oficial: pd.Series, censadas: float, umbral: float) -> pd.Series:
    """People the official total holds that no census block does, per zone.

    ``censadas`` is the urban census count including group quarters. The city-wide ratio
    official/censadas is the correction for people the census missed; what remains above
    ``umbral`` of the zone's count is returned, the rest is zero.
    """
    extra = oficial / (oficial.sum() / censadas) - censo.reindex(oficial.index).fillna(0)
    return extra.where(extra > umbral * censo.reindex(oficial.index).fillna(0), 0.0)


def al_dia(base: pd.Series, antes: pd.Series, ahora: pd.Series) -> pd.Series:
    """Move a 2018 count to today from the usual occupancy of its homes then and now.

    Gains are added (a new tower fills at the usual rate, whatever stood there); losses are
    proportional, so a block never goes below zero.
    """
    ratio = (ahora / antes.where(antes > 0)).fillna(1).clip(upper=1)
    return base * ratio + (ahora - antes).clip(lower=0)


def _areas(m: pd.DataFrame, stock: dict[int, pd.DataFrame], lot: pd.DataFrame) -> pd.DataFrame:
    """One row per area (census block or new land) with zone, stratum and homes in each year."""
    import geopandas as gpd

    a = m.rename(columns={"COD_DANE_A": "area_id"}).set_index("area_id")
    a = a[["CLAS_CCDGO", "SECU_CCNCT", "CODIGO_UPZ", "zona", "ESTRATO", "TP27_PERSO", "TVIVIENDA"]]
    # New land with homes: zone from its UPZ, stratum from the nearest block. Land outside every
    # UPZ is rural: the official totals do not cover it, so it is left out.
    con = set(stock[2026].loc[stock[2026].area_id.str.startswith("C", na=False), "area_id"])
    nuevos = lot[lot["area_id"].isin(con)].dissolve("area_id")[["geometry"]]
    pts = nuevos.set_geometry(nuevos.representative_point())
    upz = gpd.read_parquet(source_file("sdp_upz"), columns=["CODIGO_UPZ", "geometry"])
    n = gpd.sjoin(pts, upz, predicate="within").groupby(level=0).first()[["CODIGO_UPZ"]]
    pts = pts.loc[n.index]
    e = gpd.sjoin_nearest(pts, m[["ESTRATO", "geometry"]]).groupby(level=0)["ESTRATO"].first()
    n = n.assign(zona=zona_control(n["CODIGO_UPZ"]), ESTRATO=e, CLAS_CCDGO="1")
    a = pd.concat([a, n])
    for year, s in stock.items():
        g = s.groupby("area_id")[pesos.RASGOS].sum().reindex(a.index).fillna(0)
        a[[f"{c}_{year}" for c in pesos.RASGOS]] = g.to_numpy()
    return a


def _stock(a: pd.DataFrame, year: int) -> pd.DataFrame:
    return a[[f"{c}_{year}" for c in pesos.RASGOS]].set_axis(pesos.RASGOS, axis=1)


def run() -> dict:
    """Run the model; return (and write) the figures of the run."""
    import geopandas as gpd

    cfg = model_config()
    hoy = cfg["anio_estimado"]
    p, k = cfg["rangos"]["cobertura"], cfg["ajuste"]["pliegues"]
    piso, grupos = cfg["ajuste"]["piso_ponderacion"], cfg["rangos"]["grupos_tamano"]
    m = gpd.read_parquet(HARM / "manzanas.parquet")
    lot = gpd.read_parquet(HARM / "lotes.parquet")
    stock = {y: pd.read_parquet(HARM / f"viviendas_{y}.parquet") for y in (2005, 2019, 2026)}
    of = cargar_zonas()
    a = _areas(m, stock, lot)
    censo = a["TP27_PERSO"].notna()

    # ── People and homes the cadastral stock usually holds ────────────────────
    x18, x26 = (pesos.matriz(_stock(a, y), a["ESTRATO"]) for y in (2019, 2026))
    fold = pesos.pliegues(a["zona"], k)
    coef, usual = {}, {}
    for medida, campo in (("personas", "TP27_PERSO"), ("viviendas", "TVIVIENDA")):
        y = a.loc[censo, campo].to_numpy(float)
        coef[medida] = pesos.ajustar(x18[censo], y, piso)
        usual[medida] = {2018: x18 @ coef[medida], hoy: x26 @ coef[medida]}

    # ── Error of the split, on blocks whose count was hidden ──────────────────
    b = a[censo].copy()
    real = b["TP27_PERSO"].to_numpy(float)
    externa = pesos.prediccion_externa(x18[censo], real, fold[censo], piso)
    b["oculta"] = pesos.repartir(
        b.groupby("zona")["TP27_PERSO"].sum(), pd.Series(externa, b.index), b["zona"]
    )
    reparto = rangos.ajustar_error_reparto(b["oculta"].to_numpy(), real, p, grupos)
    # The same test inside census sections (about 15 blocks), for splits below a known count.
    b["oculta_seccion"] = pesos.repartir(
        b.groupby("SECU_CCNCT")["TP27_PERSO"].sum(), pd.Series(externa, b.index), b["SECU_CCNCT"]
    )
    fino = rangos.ajustar_error_reparto(b["oculta_seccion"].to_numpy(), real, p, grupos)
    b["dentro"] = rangos.cobertura_reparto(b["oculta"].to_numpy(), real, fold[censo], p, grupos)

    # ── Error of zone totals: from 2005, how well was 2018 foreseen? ──────────
    prueba = _prueba_2005(a[censo], of, x18[censo], real, fold[censo], piso)
    prueba = prueba[
        prueba[["real", "personas_2005"]].min(axis=1) >= cfg["rangos"]["personas_minimas"]
    ]
    ritmo = rangos.ritmo(of["vieja"].loc[prueba.index], of["personas"].loc[prueba.index])
    metodos = {"": "oficial", "_viv": "viviendas"}
    err_zona = {
        suf: rangos.ajustar_error_zona(prueba[col], prueba["real"], ritmo, p)
        for suf, col in metodos.items()
    }

    # ── Zone totals ───────────────────────────────────────────────────────────
    clase = pd.read_parquet(
        source_file("dane_mgn_cnpv2018_clase"), columns=["CLAS_CCDGO", "STP27_PERS"]
    )
    urbanas = float(clase.loc[clase["CLAS_CCDGO"].eq("1"), "STP27_PERS"].iloc[0])
    urb = a["CLAS_CCDGO"].eq("1")
    censo_z = a[urb].groupby("zona")["TP27_PERSO"].sum()
    sin_lugar = no_ubicadas(
        censo_z, of["personas"][2018], urbanas, cfg["personas_no_ubicadas"]["umbral"]
    )

    # ── Today, per area ───────────────────────────────────────────────────────
    control = {"personas": of["personas"][hoy] - sin_lugar, "viviendas": of["viviendas"][hoy]}
    factores = {}
    for medida, campo in (("personas", "TP27_PERSO"), ("viviendas", "TVIVIENDA")):
        u = {y: pd.Series(v, a.index) for y, v in usual[medida].items()}
        bruto = al_dia(a[campo].fillna(0), u[2018], u[hoy])
        z = bruto[urb].groupby(a.loc[urb, "zona"]).sum()
        factores[medida] = (control[medida] / z).rename("factor")
        # Village centres (clase 2) are outside the official urban totals: kept unscaled.
        f = a["zona"].map(factores[medida]).where(urb, 1.0)
        a[f"{medida}_{hoy}"] = bruto * f
        if medida == "personas":
            ciudad = control[medida].sum() / z.sum()
            a[f"personas_{hoy}_viv"] = bruto * np.where(urb, ciudad, 1.0)
    for suf, err in err_zona.items():
        est = a[f"personas_{hoy}{suf}"]
        zona_n = a["zona"].map(est.groupby(a["zona"]).sum()).to_numpy(float)
        lo, hi = rangos.combinar(
            est, *reparto.factores(est), err.semiancho(zona_n, hoy - cfg["anio_censo"])
        )
        a[f"personas_{hoy}{suf}_bajo"], a[f"personas_{hoy}{suf}_alto"] = lo, hi

    # ── Lots (private) ────────────────────────────────────────────────────────
    a["personas_2018_oculta"] = b["oculta"]
    tabla_lotes = _a_lotes(a, lot, stock, coef, hoy)

    # ── Write ─────────────────────────────────────────────────────────────────
    out, priv = out_dir(hoy), private_dir(hoy)
    priv.mkdir(parents=True, exist_ok=True)
    zonas = _zonas(of, err_zona, sin_lugar, a, urb, cfg)
    zonas.to_parquet(out / "zonas.parquet", index=False)
    geo = pd.concat([
        m.set_index("COD_DANE_A")["geometry"],
        lot[lot["area_id"].isin(a.index[~censo])].dissolve("area_id")["geometry"],
    ])  # fmt: skip
    a = gpd.GeoDataFrame(a, geometry=gpd.GeoSeries(geo, crs=m.crs).reindex(a.index), crs=m.crs)
    a.rename_axis("area_id").reset_index().to_parquet(out / "manzanas.parquet")
    b.rename_axis("area_id").reset_index().to_parquet(out / "prueba_manzanas.parquet")
    prueba.rename_axis("zona").reset_index().to_parquet(out / "prueba_zonas.parquet", index=False)
    tabla_lotes.to_parquet(priv / "lotes.parquet", index=False)
    rangos.guardar(out / "rangos.json", reparto, fino, err_zona)
    informe = {
        "coeficientes": {k_: pesos.tabla(v) for k_, v in coef.items()},
        "error_zona": {metodos[suf]: e.__dict__ for suf, e in err_zona.items()},
        "cobertura_zona": {
            col: rangos.cobertura_zona(prueba[col], prueba["real"], ritmo, p)
            for col in metodos.values()
        },
        "zonas_en_prueba": len(prueba),
        "exceso_ciudad_2018": float(of["vieja"][2018].sum() / of["personas"][2018].sum() - 1),
        "personas_no_ubicadas": {z: round(v) for z, v in sin_lugar[sin_lugar > 0].items()},
        "factores_zona": {
            k_: v.quantile([0.1, 0.5, 0.9]).round(3).tolist() for k_, v in factores.items()
        },
        "areas_nuevas": int((~censo).sum()),
        "personas_en_areas_nuevas": round(float(a.loc[~censo, f"personas_{hoy}"].sum())),
        "total_personas": round(float(a.loc[urb, f"personas_{hoy}"].sum() + sin_lugar.sum())),
        "total_oficial": int(of["personas"][hoy].sum()),
    }
    (out / "informe_modelo.json").write_text(json.dumps(informe, indent=2, ensure_ascii=False))
    return informe


def _prueba_2005(b, of, x18, real, fold, piso) -> pd.DataFrame:
    """Foresee each zone's 2018 share from 2005, four ways, and put the real one beside it.

    ``oficial``: the projection published from the 2005 census. ``oficial_base_nueva``: only its
    growth, on the same 2005 figures the others start from. ``viviendas``: 2005 people plus
    the homes built by 2018, with people-per-home figures from other zones only.
    ``sin_cambio``: 2005 shares kept. All three are scaled to the real 2018 city total, so the
    test is about who lives where, not about how many the city has.
    """
    antes = pesos.matriz(_stock(b, 2005), b["ESTRATO"])
    u05, u18 = np.zeros(len(b)), np.zeros(len(b))
    for f in np.unique(fold):
        t = fold == f
        c = pesos.ajustar(x18[~t], real[~t], piso)
        u05[t], u18[t] = antes[t] @ c, x18[t] @ c
    z = b["zona"].to_numpy()
    pob = of["personas"]
    suma = lambda v: pd.Series(v).groupby(z).sum().reindex(pob.index).fillna(0)  # noqa: E731
    out = pd.DataFrame(
        {
            "personas_2005": pob[2005],
            "real": pob[2018],
            "oficial": of["vieja"][2018].reindex(pob.index),
            "oficial_base_nueva": pob[2005] * (of["vieja"][2018] / of["vieja"][2005]),
            "viviendas": al_dia(pob[2005], suma(u05), suma(u18)),
            "sin_cambio": pob[2005],
        }
    ).astype(float)
    for col in out.columns[2:]:
        out[col] *= out["real"].sum() / out[col].sum()
    return out


def _a_lotes(a, lot, stock, coef, hoy) -> pd.DataFrame:
    """People and homes per lot in 2018 and today. Private (ADR-0006).

    An area whose people have no registered home (mostly informal settlement) spreads them by
    lot area; ``sin_registro`` marks those lots.
    """
    out = lot[["LOTCODIGO", "area_id", "area_m2"]].copy()
    est = out["area_id"].map(a["ESTRATO"]).fillna(0).astype(int)
    for year, cad in ((2018, 2019), (hoy, 2026)):
        s = stock[cad].dropna(subset=["area_id"])
        s = s.set_index("LOTCODIGO")[pesos.RASGOS].reindex(out["LOTCODIGO"]).fillna(0)
        x = pesos.matriz(s, est)
        for medida, campo in (("personas", "TP27_PERSO"), ("viviendas", "TVIVIENDA")):
            total = a[campo if year == 2018 else f"{medida}_{hoy}"]
            w = pd.Series(x @ coef[medida], out.index)
            totales = {f"{medida}_{year}": total}
            if medida == "personas" and year == 2018:
                totales["personas_2018_oculta"] = a["personas_2018_oculta"].fillna(0)
            if medida == "personas" and year == hoy:
                totales[f"personas_{hoy}_viv"] = a[f"personas_{hoy}_viv"]
            vacia = w.groupby(out["area_id"]).transform("sum").eq(0)
            w = w.where(~vacia, out["area_m2"])
            for nombre, t in totales.items():
                out[nombre] = pesos.repartir(t, w, out["area_id"])
            if medida == "personas":
                out[f"sin_registro_{year}"] = vacia & (out[f"personas_{year}"] > 0)
    return out


def _zonas(of, err, sin_lugar, a, urb, cfg) -> pd.DataFrame:
    """Official people and homes per zone and year with our range, and today's split by homes."""
    hoy, base = cfg["anio_estimado"], cfg["anio_censo"]
    t = of["personas"].stack().rename("personas").rename_axis(["zona", "anio"]).reset_index()
    v = of["viviendas"].stack().rename("viviendas").rename_axis(["zona", "anio"]).reset_index()
    t = t[t["anio"] >= base].merge(v, on=["zona", "anio"], how="left")
    por_zona = a[urb].groupby("zona")
    t["censo_2018"] = t["zona"].map(por_zona["TP27_PERSO"].sum())
    t["personas_sin_manzana"] = t["zona"].map(sin_lugar)
    viv = t["zona"].map(por_zona[f"personas_{hoy}_viv"].sum() + sin_lugar)
    t["personas_viv"] = viv.where(t["anio"].eq(hoy))
    h = (t["anio"] - base).to_numpy(float)
    for suf, col in (("", "personas"), ("_viv", "personas_viv")):
        sem = np.where(h > 0, err[suf].semiancho(t[col].fillna(1000), np.maximum(h, 1)), np.nan)
        t[f"{col}_bajo"], t[f"{col}_alto"] = t[col] * np.exp(-sem), t[col] * np.exp(sem)
    return t


def ruta(nombre: str) -> Path:
    """Path of one of this stage's outputs."""
    return (private_dir() if nombre == "lotes" else out_dir()) / f"{nombre}.parquet"
