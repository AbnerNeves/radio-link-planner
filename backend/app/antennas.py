"""Catálogo pré-cadastrado de antenas e importação/validação de CSV e JSON."""

from __future__ import annotations

import csv
import io
import json
from typing import Tuple

from pydantic import ValidationError

from .models import AntennaSpec

DEFAULT_ANTENNAS: list[AntennaSpec] = [
    AntennaSpec(
        id="dish-5g-30",
        name="Parábola Direcional 5.8 GHz 30 dBi",
        manufacturer="Referência PtP",
        gain_dbi=30.0,
        freq_min_mhz=5150.0,
        freq_max_mhz=5875.0,
        polarization="Dupla (V/H)",
        beamwidth_deg=5.8,
        source="catalogo",
    ),
    AntennaSpec(
        id="dish-5g-24",
        name="Disco Integrado 5 GHz 24 dBi",
        manufacturer="Referência PtP",
        gain_dbi=24.0,
        freq_min_mhz=5150.0,
        freq_max_mhz=5850.0,
        polarization="Dupla (V/H)",
        beamwidth_deg=9.5,
        source="catalogo",
    ),
    AntennaSpec(
        id="dish-11g-34",
        name="Parábola Alta Performance 11 GHz 34 dBi",
        manufacturer="Referência Backhaul",
        gain_dbi=34.0,
        freq_min_mhz=10700.0,
        freq_max_mhz=11700.0,
        polarization="Dupla (V/H)",
        beamwidth_deg=3.2,
        source="catalogo",
    ),
    AntennaSpec(
        id="dish-6g-32",
        name="Parábola Licenciada 6 GHz 32 dBi",
        manufacturer="Referência Backhaul",
        gain_dbi=32.0,
        freq_min_mhz=5925.0,
        freq_max_mhz=6425.0,
        polarization="Dupla (V/H)",
        beamwidth_deg=4.1,
        source="catalogo",
    ),
    AntennaSpec(
        id="yagi-900-14",
        name="Yagi Direcional 900 MHz 14 dBi",
        manufacturer="Referência Telemetria",
        gain_dbi=14.0,
        freq_min_mhz=890.0,
        freq_max_mhz=960.0,
        polarization="Vertical",
        beamwidth_deg=32.0,
        source="catalogo",
    ),
    AntennaSpec(
        id="sector-2g4-17",
        name="Painel Direcional 2.4 GHz 17 dBi",
        manufacturer="Referência ISM",
        gain_dbi=17.0,
        freq_min_mhz=2400.0,
        freq_max_mhz=2485.0,
        polarization="Dupla (V/H)",
        beamwidth_deg=24.0,
        source="catalogo",
    ),
]


class AntennaCatalogStore:
    """Armazenamento leve em memória com base padrão e antenas importadas."""

    def __init__(self) -> None:
        self._items: dict[str, AntennaSpec] = {a.id: a for a in DEFAULT_ANTENNAS}

    def list_all(self) -> list[AntennaSpec]:
        return list(self._items.values())

    def add_many(self, antennas: list[AntennaSpec]) -> list[AntennaSpec]:
        for ant in antennas:
            self._items[ant.id] = ant
        return antennas


def parse_antennas_file(filename: str, raw_bytes: bytes) -> Tuple[list[AntennaSpec], list[str]]:
    """Valida e converte arquivo CSV ou JSON exclusivo de antenas.

    Retorna (antenas_validas, lista_de_erros).
    """
    lower = filename.lower()
    if not (lower.endswith(".csv") or lower.endswith(".json")):
        return [], ["Formato não suportado. Envie exclusivamente um arquivo .csv ou .json de antenas."]

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], ["Não foi possível decodificar o arquivo como UTF-8."]

    errors: list[str] = []
    parsed: list[AntennaSpec] = []

    if lower.endswith(".json"):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            return [], [f"JSON inválido na linha {exc.lineno}: {exc.msg}"]

        if isinstance(payload, dict) and "antennas" in payload:
            rows = payload["antennas"]
        elif isinstance(payload, list):
            rows = payload
        else:
            return [], ["O JSON deve ser uma lista de antenas ou um objeto contendo a chave 'antennas'."]

        if not isinstance(rows, list) or not rows:
            return [], ["Nenhuma antena encontrada no arquivo JSON."]

        for idx, row in enumerate(rows, start=1):
            if not isinstance(row, dict):
                errors.append(f"Item #{idx}: esperado objeto JSON com dados da antena.")
                continue
            try:
                spec = AntennaSpec(
                    id=str(row.get("id") or f"imp-json-{idx}"),
                    name=str(row["name"]),
                    manufacturer=str(row.get("manufacturer", "Importada")),
                    gain_dbi=float(row["gain_dbi"]),
                    freq_min_mhz=float(row["freq_min_mhz"]),
                    freq_max_mhz=float(row["freq_max_mhz"]),
                    polarization=str(row.get("polarization", "Vertical/Horizontal")),
                    beamwidth_deg=float(row["beamwidth_deg"]) if row.get("beamwidth_deg") not in (None, "") else None,
                    source="importada",
                )
                parsed.append(spec)
            except (KeyError, ValueError, TypeError, ValidationError) as exc:
                errors.append(f"Item #{idx}: {exc}")
    else:
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            return [], ["Arquivo CSV vazio ou sem cabeçalho."]

        required_cols = {"name", "gain_dbi", "freq_min_mhz", "freq_max_mhz"}
        present = {c.strip() for c in reader.fieldnames if c}
        missing = sorted(required_cols - present)
        if missing:
            return [], [f"Colunas obrigatórias ausentes no CSV: {', '.join(missing)}."]

        for idx, row in enumerate(reader, start=2):
            clean = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k}
            if not any(clean.values()):
                continue
            try:
                spec = AntennaSpec(
                    id=clean.get("id") or f"imp-csv-{idx}",
                    name=clean["name"],
                    manufacturer=clean.get("manufacturer") or "Importada",
                    gain_dbi=float(clean["gain_dbi"]),
                    freq_min_mhz=float(clean["freq_min_mhz"]),
                    freq_max_mhz=float(clean["freq_max_mhz"]),
                    polarization=clean.get("polarization") or "Vertical/Horizontal",
                    beamwidth_deg=float(clean["beamwidth_deg"]) if clean.get("beamwidth_deg") else None,
                    source="importada",
                )
                parsed.append(spec)
            except (KeyError, ValueError, ValidationError) as exc:
                errors.append(f"Linha {idx}: {exc}")

    if not parsed and not errors:
        errors.append("Nenhuma antena válida encontrada no arquivo.")

    return parsed, errors
