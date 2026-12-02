"""Cliente de elevação com cache local SQLite e fallback resiliente.

Provedores suportados:
1. Open-Meteo Elevation API (Copernicus DEM GLO-90, gratuito, até 100 pts/req)
2. Open-Elevation API (SRTM gratuito)
3. Fallback determinístico / elevação manual quando houver indisponibilidade de rede ou rate limit.
"""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path
from typing import Sequence, Tuple

import httpx

from .config import ELEVATION_CACHE_DB, ELEVATION_PROVIDER, ELEVATION_TIMEOUT_SEC


class ElevationCache:
    """Cache local SQLite indexado por coordenadas arredondadas (4 casas ≈ 11 m)."""

    def __init__(self, db_path: Path = ELEVATION_CACHE_DB) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS elevation_cache (
                    lat_key REAL NOT NULL,
                    lon_key REAL NOT NULL,
                    elevation_m REAL NOT NULL,
                    provider TEXT NOT NULL,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (lat_key, lon_key)
                )
                """
            )
            conn.commit()

    @staticmethod
    def _key(lat: float, lon: float) -> tuple[float, float]:
        return (round(lat, 4), round(lon, 4))

    def get_many(self, coords: Sequence[tuple[float, float]]) -> dict[tuple[float, float], float]:
        keys = list({self._key(lat, lon) for lat, lon in coords})
        result: dict[tuple[float, float], float] = {}
        if not keys:
            return result
        with sqlite3.connect(self.db_path) as conn:
            for lat_k, lon_k in keys:
                row = conn.execute(
                    "SELECT elevation_m FROM elevation_cache WHERE lat_key = ? AND lon_key = ?",
                    (lat_k, lon_k),
                ).fetchone()
                if row is not None:
                    result[(lat_k, lon_k)] = float(row[0])
        return result

    def set_many(
        self, items: Sequence[tuple[float, float, float]], provider: str
    ) -> None:
        if not items:
            return
        with sqlite3.connect(self.db_path) as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO elevation_cache (lat_key, lon_key, elevation_m, provider)
                VALUES (?, ?, ?, ?)
                """,
                [(round(lat, 4), round(lon, 4), float(elev), provider) for lat, lon, elev in items],
            )
            conn.commit()


def _synthetic_fallback(coords: Sequence[tuple[float, float]]) -> list[float]:
    """Fallback suave determinístico quando nenhuma API externa está acessível."""
    out: list[float] = []
    for lat, lon in coords:
        base = 80.0 + 35.0 * math.sin(lat * 45.0) * math.cos(lon * 45.0)
        ridge = 18.0 * math.sin((lat + lon) * 120.0)
        out.append(round(max(5.0, base + ridge), 1))
    return out


async def _fetch_open_meteo(coords: Sequence[tuple[float, float]]) -> list[float]:
    elevations: list[float] = []
    async with httpx.AsyncClient(timeout=ELEVATION_TIMEOUT_SEC) as client:
        # Open-Meteo aceita até 100 coordenadas por requisição
        for start in range(0, len(coords), 100):
            chunk = coords[start : start + 100]
            lats = ",".join(f"{c[0]:.6f}" for c in chunk)
            lons = ",".join(f"{c[1]:.6f}" for c in chunk)
            resp = await client.get(
                "https://api.open-meteo.com/v1/elevation",
                params={"latitude": lats, "longitude": lons},
            )
            resp.raise_for_status()
            data = resp.json()
            vals = data.get("elevation")
            if not isinstance(vals, list) or len(vals) != len(chunk):
                raise ValueError("Resposta inesperada da API Open-Meteo Elevation.")
            elevations.extend(float(v) for v in vals)
    return elevations


async def _fetch_open_elevation(coords: Sequence[tuple[float, float]]) -> list[float]:
    payload = {"locations": [{"latitude": lat, "longitude": lon} for lat, lon in coords]}
    async with httpx.AsyncClient(timeout=ELEVATION_TIMEOUT_SEC) as client:
        resp = await client.post(
            "https://api.open-elevation.com/api/v1/lookup",
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        results = data.get("results", [])
        if len(results) != len(coords):
            raise ValueError("Resposta incompleta da API Open-Elevation.")
        return [float(item["elevation"]) for item in results]


async def get_elevations(
    coords: Sequence[tuple[float, float]],
    cache: ElevationCache | None = None,
) -> Tuple[list[float], str, str | None]:
    """Consulta elevações com cache SQLite + fallback automático entre APIs gratuitas."""
    cache = cache or ElevationCache()
    cached = cache.get_many(coords)
    missing_indices = [
        i for i, (lat, lon) in enumerate(coords) if ElevationCache._key(lat, lon) not in cached
    ]

    if not missing_indices:
        return (
            [cached[ElevationCache._key(lat, lon)] for lat, lon in coords],
            "Cache local SQLite",
            None,
        )

    missing_coords = [coords[i] for i in missing_indices]
    providers = (
        [("Open-Meteo (Copernicus DEM)", _fetch_open_meteo), ("Open-Elevation (SRTM)", _fetch_open_elevation)]
        if ELEVATION_PROVIDER == "open-meteo"
        else [("Open-Elevation (SRTM)", _fetch_open_elevation), ("Open-Meteo (Copernicus DEM)", _fetch_open_meteo)]
    )

    last_err: str | None = None
    for provider_name, fetcher in providers:
        try:
            fetched = await fetcher(missing_coords)
            cache.set_many(
                [(lat, lon, elev) for (lat, lon), elev in zip(missing_coords, fetched)],
                provider_name,
            )
            for (lat, lon), elev in zip(missing_coords, fetched):
                cached[ElevationCache._key(lat, lon)] = elev
            source = (
                f"{provider_name} + Cache local"
                if len(missing_indices) < len(coords)
                else provider_name
            )
            return ([cached[ElevationCache._key(lat, lon)] for lat, lon in coords], source, None)
        except Exception as exc:
            last_err = f"{provider_name}: {exc}"

    # Fallback gracioso quando sem internet ou API indisponível
    fallback_vals = _synthetic_fallback(missing_coords)
    for (lat, lon), elev in zip(missing_coords, fallback_vals):
        cached[ElevationCache._key(lat, lon)] = elev
    warning = (
        "APIs de elevação externas indisponíveis no momento; utilizado perfil sintético de fallback "
        f"({last_err}). Você pode ajustar manualmente as altitudes dos pontos A e B."
    )
    return (
        [cached[ElevationCache._key(lat, lon)] for lat, lon in coords],
        "Fallback local (sem acesso externo)",
        warning,
    )
