"""Unit tests for steam-trap-loss-calc (standard library unittest only).

Run from the repository root:

    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import steam_trap_loss as stl  # noqa: E402

SAMPLE_CSV = REPO_ROOT / "examples" / "sample_audit.csv"
MODULE_PATH = REPO_ROOT / "steam_trap_loss.py"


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
            text=True,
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
