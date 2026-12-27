"""Scorecard: how good the estimates are, measured against counts they never saw.

Every figure in docs/validation.md comes from here. ``run`` returns the checks that failed.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from bogota_pop.config import model_config, out_dir, source_file

SALIDA = Path("docs/validation.md")
METODOS = {
    "viviendas": ("Homes built since 2005", "Viviendas construidas desde 2005"),
    "sin_cambio": ("Assume nothing changed", "Suponer que nada cambió"),
    "oficial_base_nueva": (
        "Growth in the official projection, same starting figures",
        "Crecimiento de la proyección oficial, mismas cifras de partida",
    ),
    "oficial": (
        "Official projection as published",
        "Proyección oficial tal como se publicó",
    ),
}


def error(estimado: pd.Series, real: pd.Series) -> dict[str, float]:
    """Median miss, and share of people put in the wrong place."""
    d = (estimado - real).abs()
    return {
        "mediana": float((d / real)[real > 0].median()),
        "mal_ubicadas": float(d.sum() / 2 / real.sum()),
    }


def _tabla(filas: list[list], cabeza: list[str]) -> str:
    out = ["| " + " | ".join(cabeza) + " |", "| " + " | ".join("---" for _ in cabeza) + " |"]
    return "\n".join(out + ["| " + " | ".join(str(c) for c in f) + " |" for f in filas])


def pct(x: float, es: bool = False) -> str:
    """Percentage with one decimal, in English or Spanish style."""
    s = f"{100 * x:.1f}"
    return s.replace(".", ",") + " %" if es else s + "%"


def num(x: float, es: bool = False) -> str:
    """Whole number with thousands separators, in English or Spanish style."""
    s = f"{x:,.0f}"
    return s.replace(",", ".") if es else s


def medir() -> dict:
    """Collect every figure of the scorecard."""
    import geopandas as gpd

    cfg = model_config()
    hoy, out = cfg["anio_estimado"], out_dir()
    b = pd.read_parquet(
        out / "prueba_manzanas.parquet",
        columns=["TP27_PERSO", "oculta", "oculta_seccion", "dentro"],
    )
    z = pd.read_parquet(out / "prueba_zonas.parquet")
    t = pd.read_parquet(out / "zonas.parquet")
    a = gpd.read_parquet(out / "manzanas.parquet").set_index("area_id")
    nuevas = a[a["TP27_PERSO"].isna()].representative_point()
    upz = gpd.read_parquet(source_file("sdp_upz"), columns=["geometry"])
    s = pd.read_parquet(out / "segments_pop.parquet")
    ids = pd.read_parquet(cfg["calles"]["ids_v3"], columns=["segment_id"])["segment_id"]
    urb = a["CLAS_CCDGO"].eq("1")
    ahora = t[t["anio"].eq(hoy)]
    real = b["TP27_PERSO"]
    p = f"personas_{hoy}"
    suma = (
        a[urb]
        .groupby("zona")[[p, f"{p}_viv"]]
        .sum()
        .add(ahora.set_index("zona")["personas_sin_manzana"], axis=0)
    )
    tamano = pd.cut(b["oculta"], [0, 25, 100, 250, 1000, np.inf], right=False)
    viv = ahora["personas_viv"]
    return {
        "hoy": hoy,
        "total": float(suma[p].sum()),
        "total_viv": float(suma[f"{p}_viv"].sum()),
        "oficial": float(ahora["personas"].sum()),
        "zona_max_dif": float((suma[p] - ahora.set_index("zona")["personas"]).abs().max()),
        "manzana": error(b["oculta"], real),
        "seccion": error(b["oculta_seccion"], real),
        "cobertura": float(b["dentro"].mean()),
        "cobertura_pers": float(np.average(b["dentro"], weights=real)),
        "por_tamano": [
            (int(k.left), k.right, len(g), g["dentro"].mean(), error(g["oculta"], g["TP27_PERSO"]))
            for k, g in b.groupby(tamano, observed=True)
        ],
        "zonas": {m: error(z[m], z["real"]) for m in METODOS},
        "n_zonas": len(z),
        "distinta_zona": float((viv - ahora["personas"]).abs().sum() / 2),
        "viv_dentro": float(viv.between(ahora["personas_bajo"], ahora["personas_alto"]).mean()),
        "calles_pierde": float(1 - s[p].sum() / a[p].sum()),
        "calles_n": int((s["urbano"] & s[p].gt(0)).sum()),
        "calles_sin_dato": int(s[p].isna().sum()),
        "ids_repetidos": int(s["segment_id"].duplicated().sum()),
        "ids_urbanos_desconocidos": int((~s.loc[s["urbano"], "segment_id"].isin(ids)).sum()),
        "columnas_de_lote": [
            c for d in (a, s, t) for c in d.columns if "lot" in c.lower() or "chip" in c.lower()
        ],
        "nuevas_fuera": len(nuevas) - len(gpd.sjoin(nuevas.to_frame("geometry"), upz)),
        "negativos": int((s.select_dtypes("number") < 0).sum().sum()),
        "sin_rango": int((s[p].notna() & s[f"{p}_low"].isna()).sum()),
    }


def revisar(m: dict) -> list[str]:
    """What must hold before anything is published."""
    meta = model_config()["rangos"]["cobertura"]
    reglas = {
        "city total differs from the official one": abs(m["total"] - m["oficial"]) > 1,
        "homes version differs from the official city total": abs(m["total_viv"] - m["oficial"])
        > 1,
        "a zone differs from its official total": m["zona_max_dif"] > 1,
        "block ranges do not hold what they promise": abs(m["cobertura"] - meta) > 0.05,
        "streets lose more than 0.5% of people": abs(m["calles_pierde"]) > 0.005,
        "repeated segment ids": m["ids_repetidos"] > 0,
        "urban segment ids not in the network": m["ids_urbanos_desconocidos"] > 0,
        "lot columns in a shareable table": bool(m["columnas_de_lote"]),
        "new land outside every zone": m["nuevas_fuera"] != 0,
        "negative values": m["negativos"] > 0,
        "estimates without a range": m["sin_rango"] > 0,
    }
    return [k for k, falla in reglas.items() if falla]


def _cuerpo(m: dict, es: bool) -> str:
    def n(x):
        return num(x, es)

    def q(x):
        return pct(x, es)

    i = 1 if es else 0
    zonas = _tabla(
        [[METODOS[k][i], q(v["mediana"]), q(v["mal_ubicadas"])] for k, v in m["zonas"].items()],
        ["Método", "Error de una zona típica", "Personas en la zona equivocada"]
        if es
        else ["Method", "Miss in a typical zone", "People in the wrong zone"],
    )
    hasta = lambda a, b: f"{n(a)}+" if np.isinf(b) else f"{n(a)}-{n(b - 1)}"  # noqa: E731
    tamanos = _tabla(
        [[hasta(a, b), n(k), q(e["mediana"]), q(c)] for a, b, k, c, e in m["por_tamano"]],
        ["Personas estimadas", "Manzanas", "Error típico", "Dentro del rango"]
        if es
        else ["People estimated", "Blocks", "Typical miss", "Inside the range"],
    )
    if es:
        return f"""## Español

### ¿Las sumas cuadran?

La estimación para {m["hoy"]} suma {n(m["total"])} personas. La cifra oficial es {n(m["oficial"])}.
Al pasar de manzanas a calles se pierde el {q(m["calles_pierde"])} de las personas, las que viven a más de 200 metros de cualquier calle de la red.
Hay residentes en {n(m["calles_n"])} tramos urbanos. Otros {n(m["calles_sin_dato"])} quedan sin dato, no en cero.

### ¿Acierta dentro de una zona?

Escondimos el conteo del censo de 2018 de cada manzana, dejamos solo el total de su zona y tratamos de adivinarlo con las viviendas y el área construida.
La manzana típica falló por {q(m["manzana"]["mediana"])}. El {q(m["manzana"]["mal_ubicadas"])} de las personas quedó en otra manzana.
Si se conoce el total de la sección censal, un grupo pequeño de manzanas, el error típico baja a {q(m["seccion"]["mediana"])}.

El rango debe contener el valor real 8 de cada 10 veces. Lo contuvo en el {q(m["cobertura"])} de las manzanas, donde vive el {q(m["cobertura_pers"])} de las personas.

{tamanos}

### ¿Acierta con el cambio entre zonas?

Nos paramos en 2005 y tratamos de prever qué parte de la ciudad viviría en cada zona en 2018. Comparamos con la cifra oficial de 2018 en {m["n_zonas"]} zonas.

{zonas}

Contar las viviendas construidas acertó más que las demás formas. Por eso publicamos dos versiones de {m["hoy"]}.
Entre una y otra cambian de zona {n(m["distinta_zona"])} personas. La versión por viviendas cae dentro del rango de la oficial en el {q(m["viv_dentro"])} de las zonas.

### Lo que no pudimos comprobar

- **Calles.** No existe un conteo de residentes por calle. Usamos el error de manzanas de tamaño parecido.
- **Manzanas después de 2018.** No hay un censo posterior. El rango supone que los errores de hoy se parecen a los de antes.
- **La prueba desde 2005 favorece un poco a las viviendas.** Las que se demolieron entre 2005 y 2018 no están en el archivo, las personas por vivienda se aprendieron del censo de 2018 en otras zonas y las cifras de 2005 son las que se revisaron después de ese censo.
- **Viviendas sin registrar.** El catastro no ve los apartamentos que nadie registró después de 2018.
"""
    return f"""## English

### Do the totals add up?

The {m["hoy"]} estimate adds up to {n(m["total"])} people. The official figure is {n(m["oficial"])}.
Going from blocks to streets loses {q(m["calles_pierde"])} of people: those living more than 200 metres from any street in the network.
{n(m["calles_n"])} urban stretches have residents. Another {n(m["calles_sin_dato"])} are left with no data, not zero.

### Is it right inside a zone?

We hid every block's 2018 census count, kept only its zone's total, and tried to guess the count from homes and floor area.
The typical block missed by {q(m["manzana"]["mediana"])}. {q(m["manzana"]["mal_ubicadas"])} of people ended up in another block.
When the total of the census section (a small group of blocks) is known, the typical miss falls to {q(m["seccion"]["mediana"])}.

The range should hold the real value 8 times in 10. It did for {q(m["cobertura"])} of blocks, home to {q(m["cobertura_pers"])} of people.

{tamanos}

### Is it right about change between zones?

We stood in 2005 and tried to foresee what share of the city would live in each zone in 2018, then compared with the official 2018 figure in {m["n_zonas"]} zones.

{zonas}

Counting homes built did better than the other ways. That is why there are two versions of {m["hoy"]}.
They place {n(m["distinta_zona"])} people in different zones. The homes version falls inside the official version's range in {q(m["viv_dentro"])} of zones.

### What we could not check

- **Streets.** Nobody has counted residents by street. We use the error of blocks of similar size.
- **Blocks after 2018.** There has been no census since. The range assumes today's errors look like past ones.
- **The test from 2005 leans slightly towards homes.** Homes demolished between 2005 and 2018 are not in the file, people per home was learned from the 2018 census in other zones, and the 2005 figures are the ones revised after that census.
- **Unregistered homes.** The cadastre cannot see flats nobody registered after 2018.
"""


def run(salida: Path = SALIDA) -> list[str]:
    """Write the scorecard; return the checks that failed."""
    m = medir()
    fallas = revisar(m)
    estado = "All checks pass. · Todas las comprobaciones pasan."
    if fallas:
        estado = "**Failed · Fallaron:** " + "; ".join(fallas)
    salida.write_text(
        "# How good are the estimates? · ¿Qué tan buenas son las estimaciones?\n\n"
        "<!-- Written by `bogota-pop validate`. Do not edit by hand. -->\n\n"
        f"{estado}\n\n{_cuerpo(m, False)}\n{_cuerpo(m, True)}",
        encoding="utf-8",
    )
    return fallas
