"""Official projections, zone (UPZ) boundaries and strata from Bogotá's planning office (SDP).

Five sources in config/sources.yaml: ``dane_sdp_proyecciones_poblacion``,
``dane_sdp_proyecciones_hogares_viviendas``, ``sdp_proyecciones_upz_base2005``,
``sdp_upz`` and ``sdp_estrato_manzana``.

Things to know
    - The population file covers 112 UPZ, urban area only ("Cabecera Municipal").
    - In the households file the first column is a corrupted running number (11, 12, 13...
      where every row should say 11). Rows are read by UPZ code, never by that column.
    - ``sdp_proyecciones_upz_base2005`` was made from the 2005 census, before anyone knew the
      2018 result (8,181,047 people for 2018, against 7,387,400 in today's series). That makes
      it a fair test of how far zone projections drift. It is never used as a control total.
"""

import os
from pathlib import Path

from bogota_pop.ingest.convert import to_geoparquet

POBLACION_ID = "dane_sdp_proyecciones_poblacion"
HOGARES_ID = "dane_sdp_proyecciones_hogares_viviendas"
BASE2005_ID = "sdp_proyecciones_upz_base2005"
UPZ_ID = "sdp_upz"
ESTRATO_ID = "sdp_estrato_manzana"

HOJAS_HOGARES = {
    "Proy_Hogares_UPZ": "hogares",
    "Proy_Viviendas_Total_UPZ": "viviendas",
    "Proy_Viviendas_Ocupadas_UPZ": "viviendas_ocupadas",
}


def _sheet(raw: Path, sheet):
    import pandas as pd

    return pd.read_excel(raw, sheet_name=sheet, header=None, dtype=object, engine="calamine")


def _header_at(df, text: str) -> int:
    """Row number of the header: the first row holding ``text``."""
    hits = df.index[df.eq(text).any(axis=1)]
    if len(hits) == 0:
        raise ValueError(f"no header row with '{text}': the file layout changed")
    return int(hits[0])


def _write(df, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".part")
    df.to_parquet(tmp, compression="zstd", index=False)
    os.replace(tmp, out)


def convert_poblacion(raw: Path, out: Path) -> dict:
    """Write people per UPZ and year, all published age and sex columns kept."""
    import pandas as pd

    df = _sheet(raw, 0)
    h = _header_at(df, "Código UPZ")
    df.columns = [str(c) for c in df.loc[h]]
    df = df.loc[h + 1 :].dropna(subset=["Código UPZ"]).reset_index(drop=True)
    text = {"Departamento", "Nombre Departamento", "Municipio", "Nombre municipio"}
    text |= {"Código Localidad", "Nombre Localidad", "Código UPZ", "Nombre UPZ", "Área"}
    for col in df.columns:
        df[col] = df[col].astype(str) if col in text else pd.to_numeric(df[col]).astype("int64")
    _write(df, out)
    totals = df.groupby("AÑO")["Total"].sum()
    return {
        "rows": len(df),
        "upz": int(df["Código UPZ"].nunique()),
        "total_2018": int(totals[2018]),
        "total_2026": int(totals[2026]),
        "total_2035": int(totals[2035]),
    }


def convert_hogares(raw: Path, out: Path) -> dict:
    """Write households and dwellings per UPZ and year as one long table."""
    import pandas as pd

    parts = []
    for sheet, medida in HOJAS_HOGARES.items():
        df = _sheet(raw, sheet)
        h = _header_at(df, "Código UPZ")
        col_upz = int(df.loc[h].eq("Código UPZ").to_numpy().argmax())
        years = {i: int(v) for i, v in enumerate(df.loc[h + 1]) if str(v).isdigit()}
        body = df.loc[h + 2 :]
        body = body[pd.to_numeric(body[col_upz], errors="coerce").notna()]
        for i, year in years.items():
            parts.append(
                pd.DataFrame(
                    {
                        "Código UPZ": body[col_upz].astype(int).astype(str).to_numpy(),
                        "medida": medida,
                        "AÑO": year,
                        "valor": pd.to_numeric(body[i]).astype("int64").to_numpy(),
                    }
                )
            )
    long = pd.concat(parts, ignore_index=True)
    _write(long, out)
    v = long[long["medida"].eq("viviendas")].groupby("AÑO")["valor"].sum()
    return {
        "rows": len(long),
        "upz": int(long["Código UPZ"].nunique()),
        "viviendas_2018": int(v[2018]),
        "viviendas_2026": int(v[2026]),
    }


def convert_base2005(raw: Path, out: Path) -> dict:
    """Write the older 2005-2020 projection as UPZ, year, total."""
    import pandas as pd

    df = _sheet(raw, "Total")
    years = {i: int(v) for i, v in enumerate(df.loc[0]) if str(v).isdigit()}
    body = df.loc[1:]
    body = body[pd.to_numeric(body[2], errors="coerce").notna()]
    long = pd.concat(
        pd.DataFrame(
            {
                "codigo_upz": body[2].astype(int).astype(str).to_numpy(),
                "anio": year,
                "total": pd.to_numeric(body[i]).astype("int64").to_numpy(),
            }
        )
        for i, year in years.items()
    )
    _write(long.reset_index(drop=True), out)
    return {"rows": len(long), "total_2018": int(long.loc[long.anio.eq(2018), "total"].sum())}


def convert_estrato(raw: Path, out: Path) -> dict:
    """Write the strata polygons to GeoParquet (EPSG:9377)."""
    return to_geoparquet(raw, out)


CONVERTERS = {
    POBLACION_ID: convert_poblacion,
    HOGARES_ID: convert_hogares,
    BASE2005_ID: convert_base2005,
    ESTRATO_ID: convert_estrato,
}
