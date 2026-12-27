"""Tests for the model on small made-up data: no downloads, no real figures."""

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import LineString, box

from bogota_pop.harmonise import bloques
from bogota_pop.model import calles, estimar, pesos, rangos


def test_homes_are_distinct_properties_not_rows() -> None:
    fila = ("L1", "A", "P", "038", "50,5", "10", "S")
    rows = pd.DataFrame(
        [
            fila,
            fila,  # exact repeat
            ("L1", "A", "P", "038", "10", "10", "S"),  # another part of the same home
            ("L1", "B", "N", "001", "80", "10", "S"),
            ("L1", "C", "N", "001", "80", "10", "N"),  # not a dwelling
            ("L1", "D", "N", "999", "80", "10", "S"),  # not a residential use
        ],
        columns=["lote", "chip", "clase", "uso", "area", "vetustez", "vivienda"],
    )
    r = bloques.viviendas_por_lote(rows, ["001", "038"]).iloc[0]
    assert (r.viv_ph, r.m2_ph, r.viv_nph, r.m2_nph) == (1, 60.5, 1, 80)


def test_lot_code_without_geometry_uses_its_block() -> None:
    lot = pd.DataFrame(
        {"LOTCODIGO": ["123456789001"], "MANZCODIGO": ["123456789"], "area_id": ["M1"]}
    )
    stock = pd.DataFrame(
        {"LOTCODIGO": ["123456789001", "123456789099", "999999999001"], "viv_ph": 1, "viv_nph": 0}
    )
    got = bloques.areas_de_lotes(stock, lot)["area_id"]
    assert got.iloc[:2].tolist() == ["M1", "M1"]
    assert pd.isna(got.iloc[2])


def test_sharing_keeps_group_totals() -> None:
    g = pd.Series(["a", "a", "b", "c"])
    out = pesos.repartir(pd.Series({"a": 90, "b": 7, "c": 5}), pd.Series([1, 2, 3, 0]), g)
    assert out.tolist() == [30, 60, 7, 0]


def test_fit_recovers_known_rates_and_is_never_negative() -> None:
    rng = np.random.default_rng(1)
    stock = pd.DataFrame(rng.uniform(0, 100, (700, 4)), columns=pesos.RASGOS)
    x = pesos.matriz(stock, pd.Series(np.arange(700) % 7))
    real = rng.uniform(0, 3, x.shape[1])
    assert np.allclose(pesos.ajustar(x, x @ real, 20), real)
    assert (pesos.ajustar(x, -(x @ real), 20) >= 0).all()


def test_folds_never_split_a_zone() -> None:
    zona = pd.Series(list("aabbccddee"))
    fold = pesos.pliegues(zona, 3)
    assert (pd.Series(fold).groupby(zona).nunique() == 1).all()


def test_bringing_a_block_to_today() -> None:
    base = pd.Series([100.0, 100.0, 0.0, 50.0])
    antes = pd.Series([80.0, 80.0, 0.0, 0.0])
    ahora = pd.Series([100.0, 40.0, 60.0, 0.0])
    # gains are added, losses proportional, new land fills, unregistered blocks keep their count
    assert estimar.al_dia(base, antes, ahora).tolist() == [120, 50, 60, 50]


def test_people_without_a_block_only_where_the_gap_is_large() -> None:
    censo = pd.Series({"a": 1000.0, "b": 500.0})
    oficial = pd.Series({"a": 1010.0, "b": 700.0})
    out = estimar.no_ubicadas(censo, oficial, censadas=1710.0, umbral=0.05)
    assert out.tolist() == [0, 200]


def test_split_range_holds_what_it_promises() -> None:
    rng = np.random.default_rng(2)
    est = rng.uniform(10, 1000, 20_000)
    real = est * rng.lognormal(0, 0.3, len(est))
    hit = rangos.cobertura_reparto(est, real, np.arange(len(est)) % 5, 0.8, 8)
    assert hit.mean() == pytest.approx(0.8, abs=0.02)


def test_combined_range_is_wider_than_either_part() -> None:
    lo, hi = rangos.combinar([100.0], np.array([0.8]), np.array([1.3]), 0.2)
    assert 0 < lo[0] < 80
    assert hi[0] > 130


def test_zone_range_grows_with_time_and_shrinks_with_size() -> None:
    e = rangos.ErrorZona(c=1.0, b=-0.25, a=0.65)
    assert e.semiancho(10_000, 8) > e.semiancho(10_000, 4) > e.semiancho(50_000, 4)


def test_ranges_survive_a_round_trip(tmp_path) -> None:
    r = rangos.ErrorReparto(np.array([0.0, 5]), np.array([0.5, 0.6]), np.array([2.0, 1.5]))
    rangos.guardar(tmp_path / "r.json", r, r, {"": rangos.ErrorZona(1, -0.2, 0.6)})
    zona, _, total = rangos.leer(tmp_path / "r.json")
    assert zona.factores([4, 6])[0].tolist() == [0.5, 0.6]
    assert total[""].b == -0.2


def test_lots_go_to_the_streets_they_face() -> None:
    lines = gpd.GeoDataFrame(
        {"segment_id": ["sur", "norte"]},
        geometry=[LineString([(0, 0), (100, 0)]), LineString([(0, 110), (100, 110)])],
    )
    formas = gpd.GeoSeries(
        {
            "casa": box(10, 5, 20, 15),
            "conjunto": box(0, 5, 100, 105),
            "lejos": box(0, 5000, 10, 5010),
        }
    )
    r = calles.reparto_a_calles(formas, lines, paso=10, grande=1500, max_m=200)
    assert r[r["id"].eq("casa")][["segment_id", "parte"]].to_numpy().tolist() == [["sur", 1.0]]
    assert set(r.loc[r["id"].eq("conjunto"), "segment_id"]) == {"sur", "norte"}
    assert r.groupby("id")["parte"].sum().to_dict() == pytest.approx({"casa": 1, "conjunto": 1})


def test_shared_links_win_and_shapes_without_them_use_the_simple_rule() -> None:
    lines = gpd.GeoDataFrame(
        {"segment_id": ["sur", "norte"]},
        geometry=[LineString([(0, 0), (100, 0)]), LineString([(0, 110), (100, 110)])],
    )
    formas = gpd.GeoSeries({"casa": box(10, 5, 20, 15), "sin_lote": box(30, 5, 40, 15)})
    enlaces = pd.DataFrame(
        {
            "LOTCODIGO": ["casa", "casa", "otra"],
            "segment_id": ["sur", "norte", "sur"],
            "share": [0.25, 0.75, 1.0],
        }
    )
    regla = {"paso": 10, "grande": 1500, "max_m": 200}
    r = calles.con_enlaces(formas, lines, enlaces, **regla).set_index(["id", "segment_id"])
    assert r["parte"].to_dict() == {
        ("casa", "sur"): 0.25,
        ("casa", "norte"): 0.75,
        ("sin_lote", "sur"): 1.0,
    }
    with pytest.raises(ValueError, match="add to 1"):
        calles.con_enlaces(formas, lines, enlaces.assign(share=0.4), **regla)


def test_every_column_of_the_street_table_is_explained() -> None:
    cols = ["segment_id", "personas_2018", "personas_2018_low", "personas_2018_status"]
    doc = calles.diccionario(cols, 2026)
    assert list(doc["fields"]) == cols
    with pytest.raises(ValueError, match="rara"):
        calles.diccionario([*cols, "rara"], 2026)
