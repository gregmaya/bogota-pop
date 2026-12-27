"""How many people (or homes) a stock of cadastral homes usually holds.

The cadastre knows registered homes and floor area, not people. Many houses in Bogotá are
split into several flats that were never registered, so counting homes alone misses people.
The figures here are fitted on the 2018 census: for each stratum, people per condominium home,
per m² of condominium home, per other home and per m² of other home. All are zero or more.
"""

import numpy as np
import pandas as pd

RASGOS = ["viv_ph", "m2_ph", "viv_nph", "m2_nph"]
ESTRATOS = range(7)  # 0 = no stratum assigned


# Condominiums are fitted on pooled strata. There were few in strata 0 and 1 by 2018, too few
# to fit alone (the fit gave them nobody), and many have been built there since.
GRUPO_PH = {0: 0, 1: 0, 2: 0, 3: 1, 4: 2, 5: 3, 6: 3}


def matriz(stock: pd.DataFrame, estrato: pd.Series) -> np.ndarray:
    """Design matrix: condominium measures per pooled stratum, the others per stratum."""
    x = stock[RASGOS].to_numpy(float)
    e = estrato.to_numpy()
    g = pd.Series(e).map(GRUPO_PH).to_numpy()
    return np.hstack(
        [x[:, :2] * (g == i)[:, None] for i in sorted(set(GRUPO_PH.values()))]
        + [x[:, 2:] * (e == s)[:, None] for s in ESTRATOS]
    )


def ajustar(x: np.ndarray, y: np.ndarray, piso: float) -> np.ndarray:
    """Weighted least squares with coefficients ≥ 0.

    Block errors grow with block size, so each block is weighted by 1/sqrt(max(y, piso)).
    """
    from scipy.optimize import nnls

    w = 1 / np.sqrt(np.maximum(y, piso))
    return nnls(x * w[:, None], y * w)[0]


def pliegues(grupo: pd.Series, k: int) -> np.ndarray:
    """Fold per row, whole groups (UPZ) kept together so a test zone is never seen in the fit."""
    codes, _ = pd.factorize(grupo, sort=True)
    return codes % k


def prediccion_externa(x: np.ndarray, y: np.ndarray, fold: np.ndarray, piso: float) -> np.ndarray:
    """Prediction for each row from a fit that never saw its fold."""
    out = np.zeros(len(y))
    for f in np.unique(fold):
        t = fold == f
        out[t] = x[t] @ ajustar(x[~t], y[~t], piso)
    return out


def tabla(coef: np.ndarray) -> list[dict]:
    """Coefficients as one row per stratum, for the run report."""
    n = 2 * len(set(GRUPO_PH.values()))
    ph, nph = coef[:n].reshape(-1, 2), coef[n:].reshape(-1, 2)
    return [
        {
            "estrato": s,
            **dict(zip(RASGOS, [*ph[GRUPO_PH[s]].round(4), *nph[s].round(4)], strict=True)),
        }
        for s in ESTRATOS
    ]


def repartir(total: pd.Series, peso: pd.Series, grupo: pd.Series) -> pd.Series:
    """Share each group's total among its rows in proportion to ``peso``.

    ``total`` is indexed by group. Groups with no weight get nothing; callers handle them.
    """
    w = peso.groupby(grupo).transform("sum")
    return (grupo.map(total).fillna(0) * peso / w.where(w > 0)).fillna(0)
