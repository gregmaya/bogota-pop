"""Tests for the published map layers: privacy, both languages, colour classes."""

import copy

import pandas as pd
import pytest
import yaml

from bogota_pop.ingest.sources import load_sources
from bogota_pop.publish import etapas

CFG = yaml.safe_load(etapas.ETAPAS_YAML.read_text(encoding="utf-8"))
CAPAS = {c["id"]: c for c in CFG["layers"]}


def _entrada(layer: dict) -> dict:
    return {**layer, "public": layer.get("public", True), "fields": list(layer["values"])}


@pytest.mark.parametrize("layer", CAPAS.values(), ids=CAPAS)
def test_layer_is_bilingual_and_safe(layer: dict) -> None:
    etapas.revisar(_entrada(layer))
    for k in ("title", "about", "caution"):
        assert set(layer["plain"][k]) == {"es", "en"}
    assert set(layer["sources"]) <= set(load_sources())
    assert set(layer["credit"]) <= set(CFG["attribution"])


@pytest.mark.parametrize("level", ["lote", "construccion"])
def test_lot_layers_cannot_be_public(level: str) -> None:
    layer = _entrada(CAPAS["poblacion_2026_manzanas"]) | {"level": level}
    with pytest.raises(etapas.PrivacyError):
        etapas.revisar(layer)
    etapas.revisar(layer | {"public": False})


def test_lot_codes_cannot_reach_a_layer() -> None:
    layer = _entrada(CAPAS["poblacion_2026_manzanas"]) | {"fields": ["LOTCODIGO"]}
    with pytest.raises(etapas.PrivacyError):
        etapas.revisar(layer)


def test_missing_translation_stops_the_run() -> None:
    layer = copy.deepcopy(_entrada(CAPAS["poblacion_2026_manzanas"]))
    layer["title"]["en"] = " "
    with pytest.raises(ValueError, match=r"title\.en"):
        etapas.revisar(layer)


def test_estimates_on_few_homes_are_withheld_and_the_rest_rounded() -> None:
    df = pd.DataFrame({"personas": [7.0, 0.0, 103.0]})
    out = etapas.proteger(df, pd.Series([2.0, 0.0, 30.0]), ["personas"])["personas"]
    assert pd.isna(out[0])
    assert out[1:].tolist() == [0, 105]


def test_blocks_shown_by_2026_layers_go_through_the_privacy_rule() -> None:
    for layer in CAPAS.values():
        if layer["status"] == "estimated" and layer["level"] != "upz":
            assert layer["privacy"] == "viviendas_2026"


def test_years_share_a_series_and_the_census_year_has_no_range() -> None:
    capas = dict((y, c) for c, y in etapas._expandir(CAPAS["poblacion_zonas"], {}))
    assert len({c["id"] for c in capas.values()}) == len(capas) == 4
    assert "range" not in capas[2018]
    assert capas[2035]["range"] == {"low": "bajo", "high": "alto"}


def test_our_estimate_is_never_named_official() -> None:
    capas = etapas._expandir(CAPAS["poblacion_2026_calles"], CFG["versions"])
    (oficial, _), (propia, _) = capas
    assert oficial["title"]["en"].endswith("(official projection)")
    assert "our estimate" in propia["title"]["en"]
    assert "nuestra estimación" in propia["title"]["es"]
    assert propia["values"]["personas_100m"] == "personas_2026_viv_100m"
    assert oficial["id"] != propia["id"]


def test_colour_classes_start_at_zero_and_rise() -> None:
    c = etapas.cortes(pd.Series([0, 0, *range(1, 100)]), 8)
    assert c[0] == 0
    assert c == sorted(set(c))


def test_only_one_2026_version_is_public() -> None:
    cfg = yaml.safe_load(etapas.ETAPAS_YAML.read_text(encoding="utf-8"))
    jobs = [c for layer in cfg["layers"] for c, _ in etapas._expandir(layer, cfg["versions"])]
    private = {c["id"] for c in jobs if not c.get("public", True)}
    assert private == {c["id"] for c in jobs if c["id"].endswith("_viviendas")}
    assert len(private) == 3


def test_places_with_few_homes_carry_no_value() -> None:
    df = pd.DataFrame({"n": [12.0, 12.0, 0.0], "low": [8.0, 8.0, 0.0]})
    out = etapas.proteger(df, pd.Series([3, 4, 0]), ["n", "low"])
    assert out.loc[0].isna().all()
    assert out.loc[1].notna().all()
    assert out.loc[2].eq(0).all()
