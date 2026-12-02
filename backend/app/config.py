"""Configurações da aplicação carregadas via variáveis de ambiente."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("RLP_DATA_DIR", str(BASE_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)

HOST: str = os.getenv("RLP_HOST", "127.0.0.1")
PORT: int = int(os.getenv("RLP_PORT", "8000"))
LOG_LEVEL: str = os.getenv("RLP_LOG_LEVEL", "info")

# Provedor de elevação: "open-meteo" (padrão) ou "open-elevation"
ELEVATION_PROVIDER: str = os.getenv("RLP_ELEVATION_PROVIDER", "open-meteo")
ELEVATION_TIMEOUT_SEC: float = float(os.getenv("RLP_ELEVATION_TIMEOUT", "8.0"))
ELEVATION_CACHE_DB: Path = Path(
    os.getenv("RLP_ELEVATION_CACHE_DB", str(DATA_DIR / "elevation_cache.sqlite3"))
)

# Limites de segurança para execução leve
MAX_PROFILE_SAMPLES: int = int(os.getenv("RLP_MAX_SAMPLES", "100"))
MIN_PROFILE_SAMPLES: int = int(os.getenv("RLP_MIN_SAMPLES", "20"))
MAX_UPLOAD_BYTES: int = int(os.getenv("RLP_MAX_UPLOAD_BYTES", str(2 * 1024 * 1024)))
