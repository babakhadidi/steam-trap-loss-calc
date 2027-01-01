"""Unit tests for steam-trap-loss-calc (standard library unittest only).

Run from the repository root:

    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import math
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import steam_trap_loss as stl  # noqa: E402

SAMPLE_CSV = REPO_ROOT / "examples" / "sample_audit.csv"
SAMPLE_XLSX = REPO_ROOT / "examples" / "sample_audit.xlsx"
MODULE_PATH = REPO_ROOT / "steam_trap_loss.py"
WEB_UI = REPO_ROOT / "web" / "index.html"
PYPROJECT = REPO_ROOT / "pyproject.toml"

try:  # optional dependency, installed with the [excel] extra
    import openpyxl as _openpyxl  # noqa: F401

    HAS_OPENPYXL = True
except ImportError:  # pragma: no cover - exercised only without the extra
    HAS_OPENPYXL = False


class TestNapierReferencePoint(unittest.TestCase):
    """Known reference point: 7 bar(g), 3 mm orifice, Cd = 0.70, 8000 h/yr."""

    def setUp(self) -> None:
        self.r = stl.calculate_trap_loss(
            pressure_barg=7.0,
            orifice_mm=3.0,
            discharge_coeff=0.70,
            operating_hours_per_year=8000,
            boiler_efficiency=0.80,
            fuel_lhv_mj_per_m3=36.0,
            fuel_price_per_m3=1500.0,
            currency="IRT",
        )

    def test_gauge_to_absolute_pressure(self) -> None:
        self.assertAlmostEqual(self.r.pressure_bar_abs, 8.01325, places=9)

    def test_orifice_area(self) -> None:
        self.assertAlmostEqual(self.r.orifice_area_mm2, math.pi * 9 / 4, places=9)

    def test_steam_loss_matches_napier_equation(self) -> None:
        # Imperial Napier form: W[lb/h] = 51.43 * A[in2] * P[psia], times Cd.
        area_in2 = (math.pi * 3.0**2 / 4) / 645.16
        p_psia = (7.0 + 1.01325) * 14.5037738
        expected = 51.43 * area_in2 * p_psia * 0.70 * 0.45359237
        self.assertAlmostEqual(self.r.steam_loss_kg_per_h, expected, places=8)
        # Rounded published-value cross-check (~20.79 kg/h).
        self.assertAlmostEqual(self.r.steam_loss_kg_per_h, 20.794, places=2)
        self.assertAlmostEqual(self.r.steam_loss_kg_per_h, 20.793853, places=4)

    def test_latent_heat_at_reference_point(self) -> None:
        self.assertAlmostEqual(self.r.latent_heat_kj_per_kg, 2047.2, places=6)

    def test_annual_steam_loss(self) -> None:
        self.assertAlmostEqual(
            self.r.steam_loss_ton_per_year,
            self.r.steam_loss_kg_per_h * 8000 / 1000,
            places=9,
        )
        self.assertAlmostEqual(self.r.steam_loss_ton_per_year, 166.3508, places=3)

    def test_thermal_loss_kw(self) -> None:
        expected = self.r.steam_loss_kg_per_h * 2047.2 / 3600
        self.assertAlmostEqual(self.r.thermal_loss_kw, expected, places=9)
        self.assertAlmostEqual(self.r.thermal_loss_kw, 11.825, places=2)

    def test_energy_loss_gj_per_year(self) -> None:
        expected = self.r.steam_loss_kg_per_h * 2047.2 * 8000 / 1e6
        self.assertAlmostEqual(self.r.energy_loss_gj_per_year, expected, places=9)
        self.assertAlmostEqual(self.r.energy_loss_gj_per_year, 340.553, places=2)

    def test_fuel_waste_accounts_for_boiler_efficiency(self) -> None:
        expected = self.r.energy_loss_gj_per_year * 1000 / (0.80 * 36.0)
        self.assertAlmostEqual(self.r.fuel_waste_m3_per_year, expected, places=9)
        self.assertAlmostEqual(self.r.fuel_waste_m3_per_year, 11824.77, places=1)

    def test_annual_cost(self) -> None:
        self.assertAlmostEqual(
            self.r.annual_cost, self.r.fuel_waste_m3_per_year * 1500.0, places=6
        )
        self.assertAlmostEqual(self.r.annual_cost, 17_737_157.0, delta=1.0)

    def test_no_price_gives_no_cost(self) -> None:
        r = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0)
        self.assertIsNone(r.annual_cost)
        self.assertIsNone(r.fuel_price_per_m3)
        # Defaults documented in the brief.
        self.assertEqual(r.discharge_coeff, 0.70)
        self.assertEqual(r.operating_hours_per_year, 8000)
        self.assertEqual(r.boiler_efficiency, 0.80)
        self.assertEqual(r.fuel_lhv_mj_per_m3, 36.0)
        self.assertEqual(r.currency, "IRT")
        self.assertEqual(r.trap_count, 1)

    def test_to_dict_contains_required_keys(self) -> None:
        d = self.r.to_dict()
        for key in (
            "steam_loss_kg_per_h",
            "steam_loss_ton_per_year",
            "thermal_loss_kw",
            "energy_loss_gj_per_year",
            "fuel_waste_m3_per_year",
            "annual_cost",
        ):
            self.assertIn(key, d)
        self.assertEqual(d["annual_cost"], self.r.annual_cost)


class TestMonotonicityAndScaling(unittest.TestCase):
    def test_higher_pressure_gives_higher_loss(self) -> None:
        base = stl.calculate_trap_loss(pressure_barg=3.0, orifice_mm=3.0)
        for p in (4.0, 7.0, 10.0, 15.0, 25.0):
            higher = stl.calculate_trap_loss(pressure_barg=p, orifice_mm=3.0)
            self.assertGreater(higher.steam_loss_kg_per_h, base.steam_loss_kg_per_h)
            self.assertGreater(higher.thermal_loss_kw, base.thermal_loss_kw)
            self.assertGreater(
                higher.fuel_waste_m3_per_year, base.fuel_waste_m3_per_year
            )

    def test_larger_orifice_gives_higher_loss(self) -> None:
        base = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=2.0)
        for d in (2.5, 3.0, 4.5, 6.0, 8.0):
            larger = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=d)
            self.assertGreater(larger.steam_loss_kg_per_h, base.steam_loss_kg_per_h)

    def test_loss_scales_with_orifice_diameter_squared(self) -> None:
        a = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0)
        b = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=6.0)
        self.assertAlmostEqual(
            b.steam_loss_kg_per_h / a.steam_loss_kg_per_h, 4.0, places=9
        )

    def test_loss_scales_linearly_with_absolute_pressure(self) -> None:
        a = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0)
        b = stl.calculate_trap_loss(pressure_barg=15.0, orifice_mm=3.0)
        expected_ratio = (15.0 + stl.ATM_BAR) / (7.0 + stl.ATM_BAR)
        self.assertAlmostEqual(
            b.steam_loss_kg_per_h / a.steam_loss_kg_per_h,
            expected_ratio,
            places=9,
        )

    def test_discharge_coefficient_linear_effect(self) -> None:
        a = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0, discharge_coeff=0.6)
        b = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0, discharge_coeff=0.9)
        self.assertAlmostEqual(
            b.steam_loss_kg_per_h / a.steam_loss_kg_per_h, 0.9 / 0.6, places=9
        )

    def test_boiler_efficiency_inverse_scaling_on_fuel_waste(self) -> None:
        r80 = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0, boiler_efficiency=0.80)
        r40 = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0, boiler_efficiency=0.40)
        self.assertAlmostEqual(
            r40.fuel_waste_m3_per_year, 2.0 * r80.fuel_waste_m3_per_year, places=9
        )
        # Energy loss (steam side) is independent of boiler efficiency.
        self.assertAlmostEqual(r40.energy_loss_gj_per_year, r80.energy_loss_gj_per_year, places=9)
        self.assertAlmostEqual(r40.steam_loss_kg_per_h, r80.steam_loss_kg_per_h, places=9)

    def test_trap_count_scales_all_losses_linearly(self) -> None:
        one = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0, trap_count=1,
                                      fuel_price_per_m3=1500.0)
        three = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0, trap_count=3,
                                        fuel_price_per_m3=1500.0)
        self.assertEqual(three.trap_count, 3)
        for attr in (
            "steam_loss_kg_per_h",
            "steam_loss_ton_per_year",
            "thermal_loss_kw",
            "energy_loss_gj_per_year",
            "fuel_waste_m3_per_year",
            "annual_cost",
        ):
            self.assertAlmostEqual(getattr(three, attr), 3.0 * getattr(one, attr), places=6)

    def test_latent_heat_decreases_with_pressure(self) -> None:
        vals = [stl.latent_heat_kj_per_kg(p) for p in (1.01325, 5.01325, 10.01325, 20.01325, 26.01325)]
        self.assertEqual(vals, sorted(vals, reverse=True))


class TestLatentHeatTable(unittest.TestCase):
    def test_table_endpoints(self) -> None:
        self.assertAlmostEqual(stl.latent_heat_kj_per_kg(1.01325), 2256.5, places=6)
        self.assertAlmostEqual(stl.latent_heat_kj_per_kg(26.01325), 1830.5, places=6)

    def test_interpolation_midpoint(self) -> None:
        p1, h1 = 8.01325, 2047.2
        p2, h2 = 9.01325, 2030.3
        mid = stl.latent_heat_kj_per_kg((p1 + p2) / 2)
        self.assertAlmostEqual(mid, (h1 + h2) / 2, places=9)

    def test_interpolation_between_gauge_integers(self) -> None:
        # 2.5 bar(g) = 3.51325 bar abs, halfway between 2 and 3 bar(g) rows.
        mid = stl.latent_heat_kj_per_kg(3.51325)
        self.assertAlmostEqual(mid, (2163.0 + 2133.0) / 2, places=9)

    def test_out_of_range_raises(self) -> None:
        with self.assertRaises(ValueError):
            stl.latent_heat_kj_per_kg(0.5)
        with self.assertRaises(ValueError):
            stl.latent_heat_kj_per_kg(30.0)


class TestInputValidation(unittest.TestCase):
    def test_negative_pressure(self) -> None:
        with self.assertRaises(ValueError):
            stl.calculate_trap_loss(pressure_barg=-1.0, orifice_mm=3.0)

    def test_pressure_above_table_range(self) -> None:
        with self.assertRaises(ValueError):
            stl.calculate_trap_loss(pressure_barg=25.1, orifice_mm=3.0)
        with self.assertRaises(ValueError):
            stl.calculate_trap_loss(pressure_barg=30.0, orifice_mm=3.0)

    def test_pressure_boundaries_accepted(self) -> None:
        low = stl.calculate_trap_loss(pressure_barg=0.0, orifice_mm=3.0)
        high = stl.calculate_trap_loss(pressure_barg=25.0, orifice_mm=3.0)
        self.assertAlmostEqual(low.pressure_bar_abs, 1.01325, places=9)
        self.assertGreater(high.steam_loss_kg_per_h, low.steam_loss_kg_per_h)

    def test_zero_or_negative_orifice(self) -> None:
        for d in (0.0, -2.0):
            with self.assertRaises(ValueError):
                stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=d)

    def test_efficiency_outside_valid_range(self) -> None:
        for eff in (0.0, -0.5, 1.01, 1.5):
            with self.assertRaises(ValueError):
                stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0, boiler_efficiency=eff)
        # 100 % efficiency is the upper closed bound and must be accepted.
        r = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0, boiler_efficiency=1.0)
        self.assertEqual(r.boiler_efficiency, 1.0)

    def test_discharge_coefficient_bounds(self) -> None:
        for cd in (0.0, -0.1, 1.01):
            with self.assertRaises(ValueError):
                stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0, discharge_coeff=cd)
        r = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0, discharge_coeff=1.0)
        self.assertEqual(r.discharge_coeff, 1.0)

    def test_operating_hours_bounds(self) -> None:
        for hours in (0.0, -100.0, 8761.0):
            with self.assertRaises(ValueError):
                stl.calculate_trap_loss(
                    pressure_barg=7.0, orifice_mm=3.0, operating_hours_per_year=hours
                )

    def test_fuel_lhv_positive(self) -> None:
        for lhv in (0.0, -36.0):
            with self.assertRaises(ValueError):
                stl.calculate_trap_loss(
                    pressure_barg=7.0, orifice_mm=3.0, fuel_lhv_mj_per_m3=lhv
                )

    def test_negative_price(self) -> None:
        with self.assertRaises(ValueError):
            stl.calculate_trap_loss(
                pressure_barg=7.0, orifice_mm=3.0, fuel_price_per_m3=-5.0
            )

    def test_trap_count_validation(self) -> None:
        for count in (0, -1, 1.5):
            with self.assertRaises(ValueError):
                stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0, trap_count=count)

    def test_non_numeric_inputs(self) -> None:
        with self.assertRaises(ValueError):
            stl.calculate_trap_loss(pressure_barg="seven", orifice_mm=3.0)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            stl.calculate_trap_loss(pressure_barg=float("nan"), orifice_mm=3.0)
        with self.assertRaises(ValueError):
            stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=float("inf"))

    def test_empty_currency_rejected(self) -> None:
        with self.assertRaises(ValueError):
            stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0, currency="  ")


class TestBatchCsv(unittest.TestCase):
    def test_sample_csv_loads_five_rows(self) -> None:
        items = stl.load_batch_csv(str(SAMPLE_CSV))
        self.assertEqual(len(items), 5)
        self.assertEqual([i.tag for i in items], ["ST-01", "ST-02", "ST-03", "ST-04", "ST-05"])
        self.assertEqual(items[2].result.trap_count, 2)
        self.assertEqual(items[0].result.operating_hours_per_year, 8000)
        self.assertEqual(items[3].result.operating_hours_per_year, 6000)

    def test_batch_row_matches_single_calculation(self) -> None:
        items = stl.load_batch_csv(str(SAMPLE_CSV))
        first = items[0].result
        direct = stl.calculate_trap_loss(
            pressure_barg=7.0, orifice_mm=3.0, trap_count=1, operating_hours_per_year=8000
        )
        self.assertAlmostEqual(first.steam_loss_kg_per_h, direct.steam_loss_kg_per_h, places=9)
        self.assertAlmostEqual(first.fuel_waste_m3_per_year, direct.fuel_waste_m3_per_year, places=9)

    def test_batch_aggregation_totals(self) -> None:
        items = stl.load_batch_csv(str(SAMPLE_CSV))
        totals = stl.summarize_batch(items)
        self.assertEqual(totals["rows"], 5)
        self.assertEqual(totals["trap_count"], 6)
        self.assertAlmostEqual(
            totals["steam_loss_kg_per_h"],
            sum(i.result.steam_loss_kg_per_h for i in items),
            places=9,
        )
        self.assertAlmostEqual(
            totals["steam_loss_ton_per_year"],
            sum(i.result.steam_loss_ton_per_year for i in items),
            places=9,
        )
        self.assertAlmostEqual(
            totals["thermal_loss_kw"],
            sum(i.result.thermal_loss_kw for i in items),
            places=9,
        )
        self.assertAlmostEqual(
            totals["energy_loss_gj_per_year"],
            sum(i.result.energy_loss_gj_per_year for i in items),
            places=9,
        )
        self.assertAlmostEqual(
            totals["fuel_waste_m3_per_year"],
            sum(i.result.fuel_waste_m3_per_year for i in items),
            places=9,
        )
        self.assertIsNone(totals["annual_cost"])

    def test_batch_price_default_and_row_override(self) -> None:
        rows = [
            {"tag": "A", "pressure_barg": "5", "orifice_mm": "3"},
            {"tag": "B", "pressure": "5", "orifice": "3", "price": "2000", "currency": "USD"},
        ]
        items = stl.calculate_batch(rows, defaults={"fuel_price_per_m3": 1000.0})
        self.assertAlmostEqual(items[0].result.annual_cost,
                               items[0].result.fuel_waste_m3_per_year * 1000.0, places=6)
        self.assertAlmostEqual(items[1].result.annual_cost,
                               items[1].result.fuel_waste_m3_per_year * 2000.0, places=6)
        self.assertEqual(items[1].result.currency, "USD")
        totals = stl.summarize_batch(items)
        self.assertAlmostEqual(
            totals["annual_cost"],
            items[0].result.annual_cost + items[1].result.annual_cost,
            places=6,
        )

    def test_batch_partial_pricing(self) -> None:
        items = stl.load_batch_csv(str(SAMPLE_CSV), defaults={"fuel_price_per_m3": 1500.0})
        totals = stl.summarize_batch(items)
        self.assertAlmostEqual(totals["annual_cost"],
                               sum(i.result.annual_cost for i in items), places=6)
        self.assertEqual(totals["currency"], "IRT")
        self.assertEqual(totals["priced_rows"], 5)

    def test_batch_missing_required_column(self) -> None:
        with self.assertRaises(ValueError):
            stl.calculate_batch([{"tag": "A", "pressure_barg": "5"}])
        with self.assertRaises(ValueError):
            stl.calculate_batch([{"tag": "A", "orifice_mm": "3"}])

    def test_batch_invalid_row_reports_row_number(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            stl.calculate_batch(
                [
                    {"pressure_barg": "5", "orifice_mm": "3"},
                    {"pressure_barg": "-5", "orifice_mm": "3"},
                ]
            )
        self.assertIn("row 3", str(ctx.exception))

    def test_missing_csv_file(self) -> None:
        with self.assertRaises(FileNotFoundError):
            stl.load_batch_csv(str(REPO_ROOT / "examples" / "does-not-exist.csv"))


class TestCli(unittest.TestCase):
    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(MODULE_PATH), *args],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            cwd=str(REPO_ROOT),
        )

    def test_single_cli_json_matches_api(self) -> None:
        proc = self._run("--pressure", "7", "--orifice", "3", "--hours", "8000",
                         "--eff", "0.8", "--price", "1500", "--currency", "IRT", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        api = stl.calculate_trap_loss(
            pressure_barg=7.0, orifice_mm=3.0, operating_hours_per_year=8000,
            boiler_efficiency=0.8, fuel_price_per_m3=1500.0, currency="IRT",
        ).to_dict()
        for key, value in api.items():
            if isinstance(value, float):
                self.assertAlmostEqual(payload[key], value, places=9)
            else:
                self.assertEqual(payload[key], value)

    def test_single_cli_human_output(self) -> None:
        proc = self._run("--pressure", "7", "--orifice", "3", "--price", "1500")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Steam loss", proc.stdout)
        self.assertIn("20.79 kg/h", proc.stdout)
        self.assertIn("Annual cost", proc.stdout)
        self.assertIn("IRT", proc.stdout)

    def test_single_cli_fractional_price_not_rounded_to_zero(self) -> None:
        proc = self._run("--pressure", "7", "--orifice", "3", "--price", "0.35",
                         "--currency", "USD")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("(at 0.35 USD/m3)", proc.stdout)
        self.assertNotIn("(at 0 USD/m3)", proc.stdout)
        # Whole-number prices keep thousands separators without decimals.
        proc2 = self._run("--pressure", "7", "--orifice", "3", "--price", "1500")
        self.assertIn("(at 1,500 IRT/m3)", proc2.stdout)

    def test_single_cli_count_option(self) -> None:
        proc = self._run("--pressure", "7", "--orifice", "3", "--count", "4", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["trap_count"], 4)
        self.assertAlmostEqual(payload["steam_loss_kg_per_h"], 4 * 20.79385315027365, places=6)

    def test_batch_cli_human_table_with_totals(self) -> None:
        proc = self._run("--csv", str(SAMPLE_CSV), "--price", "1500")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout
        self.assertIn("TOTAL", out)
        self.assertIn("ST-01", out)
        self.assertIn("ST-05", out)
        self.assertIn("TOTAL facility waste", out)
        self.assertIn("IRT/yr", out)

        # Cross-check the TOTAL facility waste numbers against the API.
        items = stl.load_batch_csv(str(SAMPLE_CSV), defaults={"fuel_price_per_m3": 1500.0})
        totals = stl.summarize_batch(items)
        self.assertIn(f"{totals['steam_loss_ton_per_year']:,.1f} ton steam/yr", out)
        self.assertIn(f"{totals['fuel_waste_m3_per_year']:,.0f} m3 fuel/yr", out)

    def test_batch_cli_json(self) -> None:
        proc = self._run("--csv", str(SAMPLE_CSV), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(len(payload["items"]), 5)
        self.assertEqual(payload["totals"]["trap_count"], 6)
        self.assertIsNone(payload["totals"]["annual_cost"])

    def test_cli_missing_arguments_fails(self) -> None:
        proc = self._run("--pressure", "7")
        self.assertNotEqual(proc.returncode, 0)

    def test_cli_invalid_value_exits_nonzero(self) -> None:
        proc = self._run("--pressure", "-3", "--orifice", "3")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Error", proc.stderr)


class TestBannerAndVersion(unittest.TestCase):
    def test_version_is_0_2_0(self) -> None:
        self.assertEqual(stl.__version__, "0.2.0")
        self.assertIn('version = "0.2.0"', PYPROJECT.read_text(encoding="utf-8"))

    def test_pyproject_declares_excel_extra(self) -> None:
        text = PYPROJECT.read_text(encoding="utf-8")
        self.assertIn("[project.optional-dependencies]", text)
        self.assertIn('excel = ["openpyxl>=3.1"]', text)
        self.assertIn("dependencies = []", text)

    def test_banner_is_branded_with_engineering_symbols(self) -> None:
        banner = stl.format_banner()
        for token in ("◈ BH", "EnergyPilot AI", "Industrial Steam Audit", "babakhadidi.ir", "v0.2.0",
                      "ṁ", "η", "Δ", "h_fg", "Q"):
            self.assertIn(token, banner)
        lines = banner.splitlines()
        self.assertGreaterEqual(len(lines), 5)
        self.assertTrue(set(lines[0]) == {"═"} and set(lines[-1]) == {"═"})
        for line in lines:
            self.assertLessEqual(len(line), 72, line)

    def test_human_cli_starts_with_banner_and_keeps_report(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(MODULE_PATH), "--pressure", "7", "--orifice", "3", "--price", "1500"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO_ROOT),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.startswith("═" * 70), proc.stdout[:80])
        self.assertIn("◈ BH", proc.stdout)
        self.assertIn("20.79 kg/h", proc.stdout)

    def test_json_output_stays_pure_json_without_banner(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(MODULE_PATH), "--pressure", "7", "--orifice", "3", "--json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO_ROOT),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)  # would fail if the banner leaked into stdout
        self.assertNotIn("◈ BH", proc.stdout)
        self.assertAlmostEqual(payload["steam_loss_kg_per_h"], 20.79385315027365, places=6)

    def test_version_flag(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(MODULE_PATH), "--version"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO_ROOT),
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("0.2.0", proc.stdout)


class TestWebUi(unittest.TestCase):
    """Static checks that the single-file Web UI stays self-contained and in sync."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.html = WEB_UI.read_text(encoding="utf-8")
        cls.script = re.search(r"<script>(.*?)</script>", cls.html, re.S).group(1)

    def test_web_ui_file_exists(self) -> None:
        self.assertTrue(WEB_UI.is_file())
        self.assertGreater(len(self.html), 40_000)

    def test_brand_system_present(self) -> None:
        for token in ("BH", "EnergyPilot AI · Industrial Steam Audit", "Steam Trap Loss Calculator",
                      "#0B3238", "#E5A93B", "#D95D24", "#F6F2EA", "#D7CFC0"):
            self.assertIn(token, self.html)

    def test_brand_links_present(self) -> None:
        for url in ("https://babakhadidi.ir/", "mailto:B.hadidi@gmail.com",
                    "https://github.com/babakhadidi/steam-trap-loss-calc",
                    "https://babakhadidi.ir/%d8%aa%d9%84%d9%87-%d8%a8%d8%ae%d8%a7%d8%b1-%d8%ae%d8%b1%d8%a7%d8%a8/"):
            self.assertIn(url, self.html)
        self.assertIn("From Energy Bill to Board Decision", self.html)

    def test_zero_external_assets_all_graphics_inline(self) -> None:
        self.assertNotIn("<img", self.html)
        self.assertIsNone(re.search(r"<script[^>]+src=", self.html))
        self.assertIsNone(re.search(r"<link[^>]+stylesheet", self.html))
        self.assertNotIn("url(http", self.html)
        self.assertNotIn("file://", self.html)
        self.assertIn('<svg id="trap-schematic"', self.html)
        self.assertIn('<svg id="compare-chart"', self.html)

    def test_no_broken_script_close_in_js(self) -> None:
        self.assertNotIn("</script", self.script)

    def test_embedded_steam_table_matches_python_exactly(self) -> None:
        block = re.search(r"var SATURATED_STEAM_TABLE = \[(.*?)\];", self.script, re.S).group(1)
        pairs = re.findall(r"\[\s*([0-9.]+)\s*,\s*([0-9.]+)\s*\]", block)
        js_table = tuple((float(p), float(h)) for p, h in pairs)
        self.assertEqual(len(js_table), 26)
        self.assertEqual(js_table, stl.SATURATED_STEAM_TABLE)

    def test_embedded_constants_match_python_exactly(self) -> None:
        napier = float(re.search(r"var NAPIER_SI_CONSTANT = ([0-9.]+);", self.script).group(1))
        atm = float(re.search(r"var ATM_BAR = ([0-9.]+);", self.script).group(1))
        self.assertEqual(napier, stl.NAPIER_SI_CONSTANT)
        self.assertEqual(atm, stl.ATM_BAR)
        self.assertIn("0.52444", self.script)

    def test_equations_and_brand_annotations_present(self) -> None:
        for token in ("0.52444", "IAPWS-95", "η_boiler", "h_fg", "ṁ", "P₁", "Q", "Eq. 1", "Eq. 2", "Eq. 3"):
            self.assertIn(token, self.html)

    def test_sample_audit_rows_match_the_csv(self) -> None:
        block = re.search(r"var SAMPLE_AUDIT_ROWS = \[(.*?)\];", self.script, re.S).group(1)
        js_rows = re.findall(
            r"\{ tag: '([^']*)', location: '([^']*)', pressure_barg: '([^']*)', orifice_mm: '([^']*)', "
            r"trap_count: '([^']*)', operating_hours_per_year: '([^']*)'", block)
        with SAMPLE_CSV.open(encoding="utf-8-sig", newline="") as handle:
            csv_rows = list(csv.DictReader(handle))
        self.assertEqual(len(js_rows), 5)
        self.assertEqual(len(js_rows), len(csv_rows))
        for js_row, csv_row in zip(js_rows, csv_rows):
            self.assertEqual(js_row[0], csv_row["tag"])
            self.assertEqual(js_row[1], csv_row["location"])
            self.assertEqual(float(js_row[2]), float(csv_row["pressure_barg"]))
            self.assertEqual(float(js_row[3]), float(csv_row["orifice_mm"]))
            self.assertEqual(int(js_row[4]), int(csv_row["trap_count"]))
            self.assertEqual(float(js_row[5]), float(csv_row["operating_hours_per_year"]))

    def test_batch_and_export_controls_present(self) -> None:
        for token in ("Export CSV", "Export Excel (.xls)", "Load sample audit (5 traps)",
                      "btn-export-csv", "btn-export-xls", "btn-load-sample", "btn-upload",
                      "openpyxl"):
            self.assertTrue(token in self.html, "missing from web/index.html: " + token)
        self.assertTrue("spreadsheetml" in self.html.lower())
        # the browser Excel export is a real SpreadsheetML workbook with live SUM formulas
        self.assertIn("urn:schemas-microsoft-com:office:spreadsheet", self.script)
        self.assertIn("=SUM(R", self.script)
        self.assertIn("Loss Breakdown", self.script)
        self.assertIn("Summary &amp; Basis", self.script)

    def test_excel_export_button_is_alongside_csv_export(self) -> None:
        csv_pos = self.html.index('id="btn-export-csv"')
        xls_pos = self.html.index('id="btn-export-xls"')
        self.assertLess(csv_pos, xls_pos)
        self.assertLess(xls_pos - csv_pos, 400)


class TestExcelInput(unittest.TestCase):
    """Batch Excel (.xlsx) input — real parsing when openpyxl is installed."""

    @unittest.skipUnless(HAS_OPENPYXL, "openpyxl (the [excel] extra) is not installed")
    def test_sample_workbook_loads_and_matches_the_csv(self) -> None:
        self.assertTrue(SAMPLE_XLSX.is_file())
        from_xlsx = stl.load_batch_excel(str(SAMPLE_XLSX))
        from_csv = stl.load_batch_csv(str(SAMPLE_CSV))
        self.assertEqual(len(from_xlsx), 5)
        self.assertEqual([i.tag for i in from_xlsx], [i.tag for i in from_csv])
        for xl_item, csv_item in zip(from_xlsx, from_csv):
            self.assertAlmostEqual(xl_item.result.steam_loss_kg_per_h, csv_item.result.steam_loss_kg_per_h, places=9)
            self.assertAlmostEqual(xl_item.result.fuel_waste_m3_per_year, csv_item.result.fuel_waste_m3_per_year, places=9)
            self.assertEqual(xl_item.result.trap_count, csv_item.result.trap_count)
            self.assertEqual(xl_item.result.operating_hours_per_year, csv_item.result.operating_hours_per_year)

    @unittest.skipUnless(HAS_OPENPYXL, "openpyxl (the [excel] extra) is not installed")
    def test_load_batch_dispatches_by_suffix(self) -> None:
        xlsx_items = stl.load_batch(str(SAMPLE_XLSX), defaults={"fuel_price_per_m3": 1500.0})
        csv_items = stl.load_batch(str(SAMPLE_CSV), defaults={"fuel_price_per_m3": 1500.0})
        self.assertAlmostEqual(stl.summarize_batch(xlsx_items)["annual_cost"],
                               stl.summarize_batch(csv_items)["annual_cost"], places=6)

    @unittest.skipUnless(HAS_OPENPYXL, "openpyxl (the [excel] extra) is not installed")
    def test_generated_workbook_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.xlsx"
            wb = _openpyxl.Workbook()
            ws = wb.active
            ws.append(["tag", "location", "pressure_barg", "orifice_mm", "price"])
            ws.append(["A-1", "Line A", 7, 3, 1500])
            ws.append(["A-2", "Line B", 10, 4, None])
            ws.append([None, None, None, None, None])  # empty row is skipped
            wb.save(path)
            items = stl.load_batch_excel(str(path), defaults={"currency": "IRT"})
            self.assertEqual([i.tag for i in items], ["A-1", "A-2"])
            self.assertAlmostEqual(items[0].result.steam_loss_kg_per_h, 20.79385315027365, places=6)
            self.assertAlmostEqual(items[0].result.annual_cost, items[0].result.fuel_waste_m3_per_year * 1500.0, places=6)
            self.assertIsNone(items[1].result.annual_cost)

    @unittest.skipUnless(HAS_OPENPYXL, "openpyxl (the [excel] extra) is not installed")
    def test_empty_workbook_raises_clear_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.xlsx"
            _openpyxl.Workbook().save(path)
            with self.assertRaises(ValueError) as ctx:
                stl.load_batch_excel(str(path))
            self.assertIn("no header row", str(ctx.exception))

    def test_legacy_xls_rejected_with_message(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            stl.load_batch("examples/old_audit.xls")
        self.assertIn("legacy .xls", str(ctx.exception))
        self.assertIn(".xlsx", str(ctx.exception))

    def test_missing_excel_file(self) -> None:
        with self.assertRaises(FileNotFoundError):
            stl.load_batch_excel(str(REPO_ROOT / "examples" / "nope.xlsx"))

    def test_missing_openpyxl_gives_helpful_message(self) -> None:
        with mock.patch.dict(sys.modules, {"openpyxl": None}):
            with self.assertRaises(stl.MissingDependencyError) as ctx:
                stl.load_batch_excel(str(SAMPLE_XLSX))
            message = str(ctx.exception)
            self.assertIn("pip install openpyxl", message)
            self.assertIn("--csv", message)
            with self.assertRaises(stl.MissingDependencyError):
                stl.export_excel_report(
                    [stl.BatchItem(tag="T", location="", notes="", result=stl.calculate_trap_loss(7.0, 3.0))],
                    "unused.xlsx",
                )

    def test_cli_missing_openpyxl_exits_2_with_help(self) -> None:
        stderr = io.StringIO()
        with mock.patch.dict(sys.modules, {"openpyxl": None}):
            with contextlib.redirect_stderr(stderr):
                code = stl.main(["--excel", str(SAMPLE_XLSX), "--price", "1500"])
        self.assertEqual(code, 2)
        self.assertIn("pip install openpyxl", stderr.getvalue())

    @unittest.skipUnless(HAS_OPENPYXL, "openpyxl (the [excel] extra) is not installed")
    def test_cli_excel_json_matches_csv_json(self) -> None:
        def _run(*args: str) -> dict:
            proc = subprocess.run([sys.executable, str(MODULE_PATH), *args], capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", cwd=str(REPO_ROOT))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return json.loads(proc.stdout)

        via_excel = _run("--excel", str(SAMPLE_XLSX), "--price", "1500", "--json")
        via_csv = _run("--csv", str(SAMPLE_CSV), "--price", "1500", "--json")
        self.assertAlmostEqual(via_excel["totals"]["annual_cost"], via_csv["totals"]["annual_cost"], places=6)
        self.assertEqual(via_excel["totals"]["trap_count"], 6)

    @unittest.skipUnless(HAS_OPENPYXL, "openpyxl (the [excel] extra) is not installed")
    def test_cli_csv_flag_auto_detects_xlsx(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(MODULE_PATH), "--csv", str(SAMPLE_XLSX), "--price", "1500"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO_ROOT),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("ST-01", proc.stdout)
        self.assertIn("TOTAL", proc.stdout)

    def test_cli_excel_and_csv_together_is_an_error(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(MODULE_PATH), "--csv", str(SAMPLE_CSV), "--excel", str(SAMPLE_XLSX)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO_ROOT),
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("either --csv or --excel", proc.stderr)


@unittest.skipUnless(HAS_OPENPYXL, "openpyxl (the [excel] extra) is not installed")
class TestExcelReportOutput(unittest.TestCase):
    """Branded .xlsx report: 'Loss Breakdown' + 'Summary & Basis' sheets."""

    def _batch_items(self, price: float | None = 1500.0):
        defaults = {"fuel_price_per_m3": price, "currency": "IRT"}
        return stl.load_batch_csv(str(SAMPLE_CSV), defaults=defaults)

    def _load(self, path: Path):
        return _openpyxl.load_workbook(str(path), data_only=False)

    def test_workbook_has_two_branded_sheets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.xlsx"
            items = self._batch_items()
            stl.export_excel_report(items, str(path))
            wb = self._load(path)
            self.assertEqual(wb.sheetnames, ["Loss Breakdown", "Summary & Basis"])
            ws = wb["Loss Breakdown"]
            self.assertEqual(ws["A1"].value, stl.EXCEL_BANNER_TEXT)
            self.assertIn("BH | Babak Hadidi", ws["A1"].value)
            self.assertIn("babakhadidi.ir", ws["A1"].value)
            # dark-teal banner fill and gold bold font
            self.assertTrue(ws["A1"].fill.start_color.rgb.endswith("0B3238"))
            self.assertTrue(ws["A1"].font.bold)
            self.assertTrue(ws["A1"].font.color.rgb.endswith("FFFFFF"))

    def test_header_row_and_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.xlsx"
            stl.export_excel_report(self._batch_items(), str(path))
            ws = self._load(path)["Loss Breakdown"]
            header = [ws.cell(row=5, column=c).value for c in range(1, 15)]
            self.assertEqual(tuple(header), stl.EXCEL_COLUMNS)
            self.assertEqual(header, ["Tag", "Location", "Pressure bar(g)", "Orifice mm", "Cd", "Count",
                                      "Hours/yr", "h_fg kJ/kg", "Steam kg/h", "Steam ton/yr",
                                      "Thermal kW", "Energy GJ/yr", "Fuel Waste m3/yr", "Annual Cost"])
            head = ws.cell(row=5, column=1)
            self.assertTrue(head.fill.start_color.rgb.endswith("0B3238"))
            self.assertTrue(head.font.color.rgb.endswith("E5A93B"))
            self.assertTrue(head.font.bold)

    def test_rows_match_the_engine_and_alternate_warm_cream(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.xlsx"
            items = self._batch_items()
            stl.export_excel_report(items, str(path))
            ws = self._load(path)["Loss Breakdown"]
            for idx, item in enumerate(items):
                r = 6 + idx
                rr = item.result
                self.assertEqual(ws.cell(row=r, column=1).value, item.tag)
                self.assertEqual(ws.cell(row=r, column=2).value, item.location)
                self.assertAlmostEqual(ws.cell(row=r, column=3).value, rr.pressure_barg, places=9)
                self.assertAlmostEqual(ws.cell(row=r, column=4).value, rr.orifice_mm, places=9)
                self.assertAlmostEqual(ws.cell(row=r, column=5).value, rr.discharge_coeff, places=9)
                self.assertEqual(ws.cell(row=r, column=6).value, rr.trap_count)
                self.assertAlmostEqual(ws.cell(row=r, column=8).value, rr.latent_heat_kj_per_kg, places=9)
                self.assertAlmostEqual(ws.cell(row=r, column=9).value, rr.steam_loss_kg_per_h, places=9)
                self.assertAlmostEqual(ws.cell(row=r, column=10).value, rr.steam_loss_ton_per_year, places=9)
                self.assertAlmostEqual(ws.cell(row=r, column=11).value, rr.thermal_loss_kw, places=9)
                self.assertAlmostEqual(ws.cell(row=r, column=12).value, rr.energy_loss_gj_per_year, places=9)
                self.assertAlmostEqual(ws.cell(row=r, column=13).value, rr.fuel_waste_m3_per_year, places=9)
                self.assertAlmostEqual(ws.cell(row=r, column=14).value, rr.annual_cost, places=6)
            # alternating warm-cream rows: first white, second cream, third white ...
            self.assertTrue(ws.cell(row=6, column=1).fill.start_color.rgb.endswith("FFFFFF"))
            self.assertTrue(ws.cell(row=7, column=1).fill.start_color.rgb.endswith("F6F2EA"))
            self.assertTrue(ws.cell(row=8, column=1).fill.start_color.rgb.endswith("FFFFFF"))

    def test_total_row_uses_live_sum_formulas(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.xlsx"
            stl.export_excel_report(self._batch_items(), str(path))
            ws = self._load(path)["Loss Breakdown"]
            total = 6 + 5  # header row 5, five data rows 6..10 -> TOTAL on row 11
            self.assertEqual(ws.cell(row=total, column=1).value, "TOTAL")
            self.assertTrue(ws.cell(row=total, column=1).font.bold)
            self.assertTrue(ws.cell(row=total, column=1).fill.start_color.rgb.endswith("0B3238"))
            self.assertEqual(ws.cell(row=total, column=6).value, "=SUM(F6:F10)")
            self.assertEqual(ws.cell(row=total, column=9).value, "=SUM(I6:I10)")
            self.assertEqual(ws.cell(row=total, column=10).value, "=SUM(J6:J10)")
            self.assertEqual(ws.cell(row=total, column=11).value, "=SUM(K6:K10)")
            self.assertEqual(ws.cell(row=total, column=12).value, "=SUM(L6:L10)")
            self.assertEqual(ws.cell(row=total, column=13).value, "=SUM(M6:M10)")
            self.assertEqual(ws.cell(row=total, column=14).value, "=SUM(N6:N10)")

    def test_unpriced_rows_show_dash_and_total_is_not_priced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.xlsx"
            stl.export_excel_report(self._batch_items(price=None), str(path))
            ws = self._load(path)["Loss Breakdown"]
            self.assertEqual(ws.cell(row=6, column=14).value, "—")
            self.assertEqual(ws.cell(row=11, column=14).value, "not priced")
            self.assertEqual(ws.cell(row=11, column=9).value, "=SUM(I6:I10)")

    def test_single_trap_report_has_one_data_row(self) -> None:
        result = stl.calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0, fuel_price_per_m3=1500.0)
        item = stl.BatchItem(tag="TRAP-01", location="Single trap calculation", notes="", result=result)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "single.xlsx"
            stl.export_excel_report([item], str(path))
            ws = self._load(path)["Loss Breakdown"]
            self.assertEqual(ws.cell(row=6, column=1).value, "TRAP-01")
            self.assertAlmostEqual(ws.cell(row=6, column=9).value, 20.79385315027365, places=6)
            self.assertEqual(ws.cell(row=7, column=9).value, "=SUM(I6:I6)")
            self.assertEqual(ws.cell(row=7, column=14).value, "=SUM(N6:N6)")

    def test_summary_and_basis_sheet_content(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.xlsx"
            items = self._batch_items()
            stl.export_excel_report(items, str(path))
            wb = self._load(path)
            ws2 = wb["Summary & Basis"]
            self.assertEqual(ws2["A1"].value, stl.EXCEL_BANNER_TEXT)
            text = "\n".join(str(c.value) for row in ws2.iter_rows() for c in row if c.value is not None)
            for token in ("TOTAL FACILITY LOSSES", "Eq. 1", "Eq. 2", "Eq. 3", "0.52444", "IAPWS-95",
                          "η_boiler", "LHV", "babakhadidi.ir", "B.hadidi@gmail.com",
                          "https://github.com/babakhadidi/steam-trap-loss-calc"):
                self.assertIn(token, text)
            totals = stl.summarize_batch(items)
            # summary block numbers equal the engine totals
            values = [ws2.cell(row=r, column=2).value for r in range(1, ws2.max_row + 1)]
            self.assertTrue(any(isinstance(v, float) and math.isclose(v, totals["steam_loss_kg_per_h"], rel_tol=1e-9) for v in values))
            self.assertTrue(any(isinstance(v, float) and math.isclose(v, totals["annual_cost"], rel_tol=1e-9) for v in values))
            # a real hyperlink to the verified website
            links = [ws2.cell(row=r, column=2).hyperlink.target for r in range(1, ws2.max_row + 1)
                     if ws2.cell(row=r, column=2).hyperlink is not None]
            self.assertIn("https://babakhadidi.ir/", links)
            self.assertIn("mailto:B.hadidi@gmail.com", links)

    def test_export_rejects_empty_items(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                stl.export_excel_report([], str(Path(tmp) / "empty.xlsx"))

    def test_cli_single_out_excel(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "single_report.xlsx"
            proc = subprocess.run(
                [sys.executable, str(MODULE_PATH), "--pressure", "7", "--orifice", "3", "--price", "1500",
                 "--out-excel", str(path)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO_ROOT),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(path.is_file())
            self.assertIn("Excel report written", proc.stdout)
            self.assertIn("20.79 kg/h", proc.stdout)
            wb = self._load(path)
            self.assertEqual(wb.sheetnames, ["Loss Breakdown", "Summary & Basis"])
            self.assertAlmostEqual(wb["Loss Breakdown"].cell(row=6, column=9).value, 20.79385315027365, places=6)

    def test_cli_batch_out_excel_and_json_stays_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "batch_report.xlsx"
            proc = subprocess.run(
                [sys.executable, str(MODULE_PATH), "--csv", str(SAMPLE_CSV), "--price", "1500",
                 "--out-excel", str(path), "--json"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO_ROOT),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)  # pure JSON even when a workbook is also written
            self.assertEqual(payload["totals"]["trap_count"], 6)
            self.assertTrue(path.is_file())
            self.assertNotIn("◈ BH", proc.stdout)
            ws = self._load(path)["Loss Breakdown"]
            self.assertEqual(ws.cell(row=11, column=14).value, "=SUM(N6:N10)")

    def test_cli_excel_input_to_excel_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "from_excel.xlsx"
            proc = subprocess.run(
                [sys.executable, str(MODULE_PATH), "--excel", str(SAMPLE_XLSX), "--price", "1500",
                 "--out-excel", str(path)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO_ROOT),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("◈ BH", proc.stdout)
            self.assertIn("TOTAL", proc.stdout)
            self.assertTrue(path.is_file())
            ws = self._load(path)["Loss Breakdown"]
            self.assertEqual(ws.cell(row=11, column=1).value, "TOTAL")


if __name__ == "__main__":
    unittest.main(verbosity=2)
