"""Several layers in one tile file."""

import geopandas as gpd
import pytest
from shapely.geometry import Point

from bogota_pop.publish.etapas import juntar


def parte(campo, public=True, x=0):
    g = gpd.GeoDataFrame({campo: [1, 2]}, geometry=[Point(x, 0), Point(1, 1)], crs=9377)
    return {"id": campo, "public": public}, g


def test_shares_the_shapes_and_keeps_every_field() -> None:
    assert set(juntar([parte("a"), parte("b")])) == {"a", "b", "geometry"}


@pytest.mark.parametrize("otra", [parte("b", public=False), parte("b", x=5), parte("a")])
def test_refuses_what_must_not_be_mixed(otra) -> None:
    with pytest.raises(ValueError):
        juntar([parte("a"), otra])
