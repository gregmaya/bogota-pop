"""Put census blocks, cadastral lots and zones on one footing.

Writes to data/interim/harmonise/:
  manzanas.parquet   one row per census block: zone (UPZ), stratum, counts
  lotes.parquet      one row per lot: the area (census block or new block) it belongs to
  viviendas_{2005,2019,2026}.parquet   homes and residential floor area per lot
"""

import logging
from pathlib import Path

from bogota_pop.config import INTERIM, model_config, source_file

log = logging.getLogger(__name__)
OUT = INTERIM / "harmonise"

CENSO = ["COD_DANE_A", "CLAS_CCDGO", "SECU_CCNCT", "TP27_PERSO", "TVIVIENDA", "TP16_HOG"]


def zona_control(upz):
    """Zone used for official totals: the UPZ, after the merges in model.yaml."""
    return upz.replace(model_config()["zonas_unidas"])


def manzanas():
    """Census blocks with UPZ (nearest one when outside all, as DANE does) and stratum."""
    import geopandas as gpd

    m = gpd.read_parquet(source_file("dane_mgn_cnpv2018_manzana"), columns=[*CENSO, "geometry"])
    upz = gpd.read_parquet(source_file("sdp_upz"), columns=["CODIGO_UPZ", "geometry"])
    est = gpd.read_parquet(source_file("sdp_estrato_manzana"), columns=["ESTRATO", "geometry"])
    pts = gpd.GeoDataFrame(m[["COD_DANE_A"]], geometry=m.representative_point(), crs=m.crs)
    near = gpd.sjoin_nearest(pts, upz, distance_col="dist_upz_m").drop_duplicates("COD_DANE_A")
    m = m.merge(near[["COD_DANE_A", "CODIGO_UPZ", "dist_upz_m"]], on="COD_DANE_A", validate="1:1")
    inside = gpd.sjoin(pts, est, predicate="within").drop_duplicates("COD_DANE_A")
    m = m.merge(inside[["COD_DANE_A", "ESTRATO"]], on="COD_DANE_A", how="left", validate="1:1")
    m["ESTRATO"] = m["ESTRATO"].fillna(0).astype(int)
    m["zona"] = zona_control(m["CODIGO_UPZ"])
    return m


def viviendas_por_lote(rows, usos: list[str]):
    """Homes and residential floor area per lot from Predio rows.

    ``rows`` needs lote, chip, clase, uso, area, vetustez, vivienda (text). Repeated rows are
    removed first: the file lists a property once per building part, so counting rows would
    count some homes several times. Homes are distinct ``chip`` flagged as dwellings.
    ``PRECLASE`` "P" is condominium (PH), anything else is not (NPH).
    """
    import duckdb
    import pandas as pd

    con = duckdb.connect()
    con.register("filas", rows)
    con.register("usos", pd.DataFrame({"uso": usos}))
    return con.sql(
        """
        with d as (select distinct * from filas
                   where vivienda = 'S' and uso in (select uso from usos)),
        h as (select lote, chip, any_value(clase) = 'P' as ph,
                     sum(coalesce(try_cast(replace(area, ',', '.') as double), 0)) as m2
              from d group by lote, chip)
        select lote as LOTCODIGO,
               count(*) filter (ph) as viv_ph,
               coalesce(sum(m2) filter (ph), 0) as m2_ph,
               count(*) filter (not ph) as viv_nph,
               coalesce(sum(m2) filter (not ph), 0) as m2_nph
        from h group by lote order by lote
        """
    ).df()


def lotes(m):
    """Lots with the area they belong to.

    A lot joins the census block holding its centre, or the nearest within the distance in
    model.yaml. Lots further out sit on land with no 2018 block; they form a new area, one per
    cadastral block (``C`` + code), with no 2018 count.
    """
    import geopandas as gpd

    maxd = model_config()["cruce"]["distancia_max_lote_manzana_m"]
    lot = gpd.read_parquet(
        source_file("uaecd_lote"), columns=["LOTCODIGO", "MANZCODIGO", "geometry"]
    ).drop_duplicates("LOTCODIGO")
    lot["area_m2"] = lot.area
    pts = lot.set_geometry(lot.representative_point())
    near = gpd.sjoin_nearest(
        pts, m[["COD_DANE_A", "geometry"]], max_distance=maxd, distance_col="dist_m"
    ).drop_duplicates("LOTCODIGO")
    lot = lot.merge(near[["LOTCODIGO", "COD_DANE_A", "dist_m"]], on="LOTCODIGO", how="left")
    lot["area_id"] = lot["COD_DANE_A"].fillna("C" + lot["MANZCODIGO"])
    log.info("lots: %d in a 2018 block, %d on new land", lot.COD_DANE_A.notna().sum(),
             lot.COD_DANE_A.isna().sum())  # fmt: skip
    return lot


def _read_predio(year: int):
    import pandas as pd

    names = ["lote", "chip", "clase", "uso", "area", "vetustez", "vivienda"]
    if year == 2019:
        cols = ["Barmanpre", "PreChip", "PreClase", "PreCUso", "PreAUso", "PreVetustz"]
        df = pd.read_parquet(source_file("uaecd_predio_2019"), columns=[*cols, "PreUVivien"])
        return df[[*cols, "PreUVivien"]].set_axis(names, axis=1)
    cols = ["BARMANPRE", "PRECHIP", "PRECLASE", "PRECUSO", "PREAUSO", "PREVETUSTZ", "PREUVIVIEN"]
    return pd.read_parquet(source_file("uaecd_predio"), columns=cols)[cols].set_axis(names, axis=1)


def areas_de_lotes(stock, lot):
    """Add ``area_id`` to a homes table.

    A lot code with no geometry today (merged or renumbered since) takes the commonest area of
    its cadastral block, the first nine digits of the code.
    """
    import pandas as pd

    direct = lot.set_index("LOTCODIGO")["area_id"]
    byblock = lot.groupby("MANZCODIGO")["area_id"].agg(lambda s: s.mode().iat[0])
    a = stock["LOTCODIGO"].map(direct)
    via = a.isna()
    a = a.fillna(stock["LOTCODIGO"].str[:9].map(byblock))
    lost = stock.loc[a.isna(), ["viv_ph", "viv_nph"]].to_numpy().sum()
    log.info("homes placed through their cadastral block: %d; not placed: %d",
             stock.loc[via & a.notna(), ["viv_ph", "viv_nph"]].to_numpy().sum(), lost)  # fmt: skip
    return pd.concat([stock, a.rename("area_id")], axis=1)


def run(out: Path = OUT) -> None:
    """Build every harmonised table."""
    import pandas as pd

    out.mkdir(parents=True, exist_ok=True)
    m = manzanas()
    lot = lotes(m)
    m.to_parquet(out / "manzanas.parquet")
    lot.to_parquet(out / "lotes.parquet")
    usos = model_config()["usos_residenciales"]
    p19, p26 = _read_predio(2019), _read_predio(2026)
    built = pd.to_numeric(p19["vetustez"], errors="coerce")
    # 2005: the homes of the 2019 file that were already there. Homes demolished in between are
    # not in the file, so this undercounts zones that were rebuilt.
    for year, rows in ((2005, p19[built <= 2005]), (2019, p19), (2026, p26)):
        stock = areas_de_lotes(viviendas_por_lote(rows, usos), lot)
        stock.to_parquet(out / f"viviendas_{year}.parquet", index=False)
        log.info("homes %d: %d", year, stock[["viv_ph", "viv_nph"]].to_numpy().sum())
