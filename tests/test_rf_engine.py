"""Testes unitários do motor RF, importação de antenas e geração de PDF/PNG."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.antennas import parse_antennas_file
from backend.app.models import LinkCalculationRequest, ObstacleInput, RadioParams, SiteInput
from backend.app.pdf_report import build_pdf_report, render_profile_png
from backend.app.rf_engine import (
    calculate_radio_link,
    earth_bulge_m,
    free_space_path_loss_db,
    fresnel_radius_m,
    haversine_distance_km,
    interpolate_great_circle,
    knife_edge_diffraction_db,
)


class TestRFEngine(unittest.TestCase):
    def test_fspl_and_fresnel_known_values(self) -> None:
        # 10 km @ 5800 MHz -> FSPL ≈ 127.72 dB
        fspl = free_space_path_loss_db(10.0, 5800.0)
        self.assertAlmostEqual(fspl, 127.72, delta=0.05)

        # Midpoint of 10 km (d1=5, d2=5) @ 5800 MHz -> F1 ≈ 11.37 m
        f1 = fresnel_radius_m(5.0, 5.0, 5800.0)
        self.assertAlmostEqual(f1, 11.37, delta=0.08)

        # Earth bulge at midpoint of 20 km (d1=10, d2=10) with k=4/3 -> ≈ 5.89 m
        bulge = earth_bulge_m(10.0, 10.0, 4.0 / 3.0)
        self.assertAlmostEqual(bulge, 5.89, delta=0.05)

        # Knife-edge grazing (nu=0) -> ≈ 6.03 dB
        self.assertAlmostEqual(knife_edge_diffraction_db(0.0), 6.03, delta=0.1)

    def test_clear_link_approved_and_obstructed_link_rejected(self) -> None:
        site_a = SiteInput(name="Torre A", lat=-3.1019, lon=-60.0250, ground_elevation_m=55.0, tower_height_m=35.0)
        site_b = SiteInput(name="Torre B", lat=-3.0450, lon=-59.9800, ground_elevation_m=60.0, tower_height_m=35.0)
        radio = RadioParams(
            frequency_mhz=5800.0,
            tx_power_dbm=27.0,
            cable_loss_a_db=2.0,
            cable_loss_b_db=2.0,
            rx_sensitivity_dbm=-82.0,
            target_fade_margin_db=15.0,
            antenna_a_gain_dbi=30.0,
            antenna_b_gain_dbi=30.0,
        )
        req_ok = LinkCalculationRequest(site_a=site_a, site_b=site_b, radio=radio, profile_samples=40)
        coords = interpolate_great_circle(site_a.lat, site_a.lon, site_b.lat, site_b.lon, 40)
        flat_elevs = [55.0] * 40
        res_ok = calculate_radio_link(req_ok, coords, flat_elevs, "Teste unitário")
        self.assertEqual(res_ok.status, "APROVADO")
        self.assertGreater(res_ok.budget.fade_margin_obtained_db, 15.0)

        # Adiciona prédio alto bloqueando completamente a LOS no meio do enlace
        dist = haversine_distance_km(site_a.lat, site_a.lon, site_b.lat, site_b.lon)
        req_fail = LinkCalculationRequest(
            site_a=site_a,
            site_b=site_b,
            radio=radio,
            obstacles=[
                ObstacleInput(
                    id="b1",
                    name="Edifício Central",
                    type="predio",
                    distance_km=round(dist / 2.0, 3),
                    height_m=55.0,
                )
            ],
            profile_samples=40,
        )
        res_fail = calculate_radio_link(req_fail, coords, flat_elevs, "Teste unitário")
        self.assertEqual(res_fail.status, "REPROVADO")
        self.assertLess(res_fail.min_clearance_m, 0.0)
        self.assertGreater(res_fail.budget.diffraction_loss_db, 10.0)

        # Verifica geração de PNG e PDF reais
        png = render_profile_png(req_fail, res_fail)
        pdf = build_pdf_report(req_fail, res_fail)
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertTrue(pdf.startswith(b"%PDF"))

    def test_antenna_csv_and_json_validation(self) -> None:
        csv_path = ROOT / "examples" / "antenas_exemplo.csv"
        parsed_csv, errs_csv = parse_antennas_file(csv_path.name, csv_path.read_bytes())
        self.assertEqual(len(errs_csv), 0)
        self.assertEqual(len(parsed_csv), 5)

        json_path = ROOT / "examples" / "antenas_exemplo.json"
        parsed_json, errs_json = parse_antennas_file(json_path.name, json_path.read_bytes())
        self.assertEqual(len(errs_json), 0)
        self.assertEqual(len(parsed_json), 3)

        # Arquivo inválido deve retornar erro claro
        bad_parsed, bad_errs = parse_antennas_file("invalido.txt", b"qualquer coisa")
        self.assertEqual(len(bad_parsed), 0)
        self.assertGreater(len(bad_errs), 0)


if __name__ == "__main__":
    unittest.main()
