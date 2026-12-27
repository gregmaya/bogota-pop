"""Likely ranges. None of the official sources publishes one, so these are ours.

Two things can go wrong, and each is measured on a real past case:

1. The zone total. We start from 2005, estimate 2018 the way we now estimate today, and
   compare with what the 2018 census showed. For the official split we use the projection
   the city published from the 2005 census; for the split by homes, homes built by 2018.
   The misses give the size of error to expect, smaller for fewer years ahead.
2. The split inside a zone. Hide every block count, share the zone total by homes and floor
   area, and compare with the census.

Both are ratios, so ranges are lopsided: 100 (70-140), never below zero. The two are combined
as independent errors.
"""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class ErrorZona:
    """Half-width, in logs, of the range of a zone total: ``c * size**b * years**a``."""

    c: float
    b: float
    a: float

    def semiancho(self, personas, anios) -> np.ndarray:
        """Half-width for a zone of ``personas`` people, ``anios`` years after the census."""
        size = np.maximum(np.asarray(personas, float), 1000)
        return self.c * size**self.b * np.asarray(anios, float) ** self.a


def _cuantil(x: np.ndarray, p: float) -> float:
    """Quantile with the small-sample correction used for prediction ranges."""
    n = len(x)
    return float(np.quantile(x, min(1.0, p * (n + 1) / n)))


def ritmo(vieja: pd.DataFrame, nueva: pd.DataFrame) -> float:
    """How fast zone errors grow with time: ``a`` in error = years**a.

    Rows are zones, columns the years 2005-2018. Between censuses the official back series
    stands in for the truth.
    """
    err = np.log(vieja / nueva)
    years = np.arange(3, 14)
    ancho = [np.subtract(*err[2005 + h].quantile([0.9, 0.1])) for h in years]
    return float(np.polyfit(np.log(years), np.log(ancho), 1)[0])


def ajustar_error_zona(estimado: pd.Series, real: pd.Series, a: float, p: float) -> ErrorZona:
    """Fit the zone error from a 13-year-ahead estimate of 2018 and what 2018 turned out to be."""
    e = np.log(estimado / real).abs().to_numpy()
    size = estimado.to_numpy()
    b = min(0.0, float(np.polyfit(np.log(size), np.log(e + 0.01), 1)[0]))
    return ErrorZona(c=_cuantil(e / size**b, p) / 13**a, b=b, a=a)


def cobertura_zona(estimado: pd.Series, real: pd.Series, a: float, p: float) -> float:
    """Leave one zone out, fit, and check whether its 2018 result falls in the range."""
    hits = []
    for z in estimado.index:
        m = ajustar_error_zona(estimado.drop(index=z), real.drop(index=z), a, p)
        hits.append(abs(np.log(estimado[z] / real[z])) <= m.semiancho(estimado[z], 13))
    return float(np.mean(hits))


@dataclass(frozen=True)
class ErrorReparto:
    """Low and high multipliers of a shared-out estimate, by its size."""

    cortes: np.ndarray  # lower edge of each size class, ascending
    bajo: np.ndarray
    alto: np.ndarray

    def factores(self, estimado) -> tuple[np.ndarray, np.ndarray]:
        """Multipliers (low, high) for each estimate."""
        i = np.clip(np.searchsorted(self.cortes, np.asarray(estimado), side="right") - 1, 0, None)
        return self.bajo[i], self.alto[i]


def ajustar_error_reparto(
    estimado: np.ndarray, real: np.ndarray, p: float, grupos: int
) -> ErrorReparto:
    """Quantiles of real/estimated in classes of equal count of the estimate."""
    ok = estimado > 0
    est, ratio = estimado[ok], real[ok] / estimado[ok]
    cortes = np.quantile(est, np.arange(grupos) / grupos)
    clase = np.searchsorted(cortes, est, side="right") - 1
    tail = (1 - p) / 2
    q = np.array([np.quantile(ratio[clase == g], [tail, 1 - tail]) for g in range(grupos)])
    return ErrorReparto(cortes, np.minimum(q[:, 0], 1.0), np.maximum(q[:, 1], 1.0))


def cobertura_reparto(
    estimado: np.ndarray, real: np.ndarray, fold: np.ndarray, p: float, grupos: int
) -> np.ndarray:
    """For each row, is the truth inside a range fitted on the other folds?"""
    hit = np.zeros(len(real), bool)
    for f in np.unique(fold):
        t = fold == f
        lo, hi = ajustar_error_reparto(estimado[~t], real[~t], p, grupos).factores(estimado[t])
        hit[t] = (real[t] >= estimado[t] * lo) & (real[t] <= estimado[t] * hi)
    return hit


def combinar(estimado, bajo, alto, semiancho_zona) -> tuple[np.ndarray, np.ndarray]:
    """Range of an estimate with both errors, treated as independent."""
    est = np.asarray(estimado, float)
    lo = np.log(np.maximum(bajo, 0.01))
    hi = np.log(alto)
    z = np.asarray(semiancho_zona, float)
    return est * np.exp(-np.hypot(lo, z)), est * np.exp(np.hypot(hi, z))


def guardar(path: Path, reparto: ErrorReparto, fino: ErrorReparto, zona: dict[str, ErrorZona]):
    """Write the fitted errors, so later stages use the same ones."""
    lista = lambda e: {k: v.tolist() for k, v in e.__dict__.items()}  # noqa: E731
    doc = {"zona": lista(reparto), "seccion": lista(fino)}
    doc["total_zona"] = {k: v.__dict__ for k, v in zona.items()}
    path.write_text(json.dumps(doc, indent=2))


def leer(path: Path) -> tuple[ErrorReparto, ErrorReparto, dict[str, ErrorZona]]:
    """Read what ``guardar`` wrote: split error in a zone, in a section, and zone totals."""
    doc = json.loads(path.read_text())
    arr = lambda d: ErrorReparto(**{k: np.array(v) for k, v in d.items()})  # noqa: E731
    zona = {k: ErrorZona(**v) for k, v in doc["total_zona"].items()}
    return arr(doc["zona"]), arr(doc["seccion"]), zona
