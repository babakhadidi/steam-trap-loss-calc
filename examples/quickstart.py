#!/usr/bin/env python3
"""Quickstart example for steam-trap-loss-calc.

ALL numbers in this file (pressures, orifice sizes, hours, prices) are
ILLUSTRATIVE / HYPOTHETICAL examples chosen to show the method. Replace them
with your own measured data before using the result for any decision.

Run from the repository root:

    python3 examples/quickstart.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Allow running directly from the repository without installing the package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from steam_trap_loss import (  # noqa: E402
    calculate_trap_loss,
    load_batch_csv,
    summarize_batch,
)

SAMPLE_CSV = Path(__file__).resolve().parent / "sample_audit.csv"


def main() -> None:
    print("=" * 68)
    print("QUICKSTART 1 - Single failed-open trap (ILLUSTRATIVE VALUES)")
    print("=" * 68)
    result = calculate_trap_loss(
        pressure_barg=7.0,          # bar gauge (illustrative)
        orifice_mm=3.0,             # trap seat diameter, mm (illustrative)
        discharge_coeff=0.70,       # default screening value
        operating_hours_per_year=8000,
        boiler_efficiency=0.80,
        fuel_lhv_mj_per_m3=36.0,    # natural gas, MJ/m³
        fuel_price_per_m3=1500.0,   # illustrative price per m³
        currency="IRT",
    )
    print(f"Steam loss          : {result.steam_loss_kg_per_h:.2f} kg/h")
    print(f"Annual steam loss   : {result.steam_loss_ton_per_year:.1f} ton/yr")
    print(f"Thermal loss        : {result.thermal_loss_kw:.2f} kW")
    print(f"Annual energy loss  : {result.energy_loss_gj_per_year:.1f} GJ/yr")
    print(f"Fuel waste          : {result.fuel_waste_m3_per_year:,.0f} m³/yr")
    print(
        f"Annual cost         : {result.annual_cost:,.0f} {result.currency}/yr "
        "(illustrative price)"
    )

    print()
    print("=" * 68)
    print("QUICKSTART 2 - Batch audit CSV (ILLUSTRATIVE / HYPOTHETICAL DATA)")
    print("=" * 68)
    items = load_batch_csv(
        str(SAMPLE_CSV),
        defaults={"fuel_price_per_m3": 1500.0, "currency": "IRT"},
    )
    for item in items:
        r = item.result
        print(
            f"{item.tag:6s} {item.location:22s} "
            f"{r.steam_loss_kg_per_h:7.2f} kg/h  "
            f"{r.steam_loss_ton_per_year:7.1f} ton/yr  "
            f"{r.thermal_loss_kw:6.2f} kW"
        )
    totals = summarize_batch(items)
    print("-" * 68)
    print(
        f"TOTAL ({totals['trap_count']} traps): "
        f"{totals['steam_loss_kg_per_h']:.2f} kg/h | "
        f"{totals['steam_loss_ton_per_year']:.1f} ton/yr | "
        f"{totals['thermal_loss_kw']:.2f} kW | "
        f"{totals['fuel_waste_m3_per_year']:,.0f} m³ fuel/yr | "
        f"{totals['annual_cost']:,.0f} {totals['currency']}/yr"
    )
    print()
    print("Reminder: all figures above are illustrative screening estimates.")


if __name__ == "__main__":
    main()
