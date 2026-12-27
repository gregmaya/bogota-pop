"""Tests for the planning office (SDP) converters, on tiny workbooks laid out like the real ones."""

import pandas as pd

from bogota_pop.ingest import sdp


def _book(path, sheets: dict[str, list[list]]) -> None:
    with pd.ExcelWriter(path) as w:
        for name, rows in sheets.items():
            pd.DataFrame(rows).to_excel(w, sheet_name=name, header=False, index=False)


def test_population_skips_title_and_footer(tmp_path) -> None:
    head = ["Código UPZ", "Nombre UPZ", "AÑO", "Total"]
    rows = [["Proyecciones", None, None, None], head]
    rows += [[1, "Uno", y, 10] for y in (2018, 2026, 2035)] + [[None, "Fuente: DANE", None, None]]
    _book(tmp_path / "p.xlsx", {"Hoja": rows})
    info = sdp.convert_poblacion(tmp_path / "p.xlsx", tmp_path / "p.parquet")
    assert (info["rows"], info["upz"], info["total_2026"]) == (3, 1, 10)


def test_homes_are_read_by_zone_code_not_by_the_broken_first_column(tmp_path) -> None:
    rows = [
        ["Cod", "Código UPZ", "Viviendas", None],
        [None, None, 2018, 2026],
        [11, 1, 100, 120],
        [12, 2, 50, 60],
        ["Fuente", None, None, None],
    ]
    _book(tmp_path / "h.xlsx", {s: rows for s in sdp.HOJAS_HOGARES})
    sdp.convert_hogares(tmp_path / "h.xlsx", tmp_path / "h.parquet")
    t = pd.read_parquet(tmp_path / "h.parquet").query("medida == 'viviendas' and AÑO == 2026")
    assert dict(zip(t["Código UPZ"], t["valor"], strict=True)) == {"1": 120, "2": 60}


def test_older_projection(tmp_path) -> None:
    rows = [["Loc", "Nombre", "UPZ", 2005, 2018], [1, "a", 9, 5, 8], [None, "Total", None, 5, 8]]
    _book(tmp_path / "v.xlsx", {"Total": rows})
    info = sdp.convert_base2005(tmp_path / "v.xlsx", tmp_path / "v.parquet")
    assert info == {"rows": 2, "total_2018": 8}
