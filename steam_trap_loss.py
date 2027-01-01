"""steam_trap_loss.py
==================

Steam trap (failed-open) steam, energy, fuel and cost loss calculator.

Zero external dependencies (Python 3.9+ standard library only). Works both as
an importable module and as a command-line tool::

    from steam_trap_loss import calculate_trap_loss

    result = calculate_trap_loss(pressure_barg=7.0, orifice_mm=3.0,
                                 fuel_price_per_m3=1500, currency="IRT")
    print(result.steam_loss_kg_per_h)

    python3 steam_trap_loss.py --pressure 7 --orifice 3 --price 1500 --currency IRT
    python3 steam_trap_loss.py --csv examples/sample_audit.csv --price 1500
    python3 steam_trap_loss.py --excel examples/sample_audit.xlsx --price 1500

The core calculator is standard-library only. Optional Excel support (reading a
batch audit from ``--excel`` / a ``.xlsx`` path and writing a branded workbook
report with ``--out-excel``) uses ``openpyxl``, installed with the ``excel``
extra (``pip install "steam-trap-loss-calc[excel]"``); openpyxl is imported
lazily, only when an Excel feature is actually used.

Engineering basis
-----------------
Steam escaping through a failed-open trap seat (or any small sharp-edged
orifice) is treated as choked (critical) flow of dry saturated steam. The
classic Napier orifice equation in its published imperial form is::

    W [lb/h] = 51.43 * A [in²] * P [psia]          (ideal nozzle flow, Cd = 1)

Converted exactly (1 lb = 0.45359237 kg, 1 in² = 645.16 mm²,
1 bar = 14.5037738 psi) this is::

    m_dot [kg/h] = 0.52444 * Cd * A [mm²] * P_abs [bar]

with ``A = pi * d² / 4`` for an equivalent circular leak orifice of diameter
``d`` (mm), ``P_abs = pressure_barg + 1.01325`` bar (standard atmosphere) and
``Cd`` the discharge coefficient (default 0.70, a realistic screening value for
a sharp / worn steam trap seat or a small orifice; use the trap maker's
discharge-orifice data and a calibrated Cd where available).

Assumptions and limits
----------------------
* Dry saturated steam; superheated steam is less dense and leaks slightly less.
* Choked flow: valid while the downstream absolute pressure is below about
  58 % of the upstream absolute pressure (always true when discharging to
  atmosphere and true for most condensate return systems). Below roughly
  1 bar(g) the flow may no longer be choked and the equation overstates it.
* A fully failed-open trap passing its full seat/orifice area; a partly
  leaking trap passes a fraction of this (apply a share-of-full-flow factor).
* The latent heat of vaporisation ``h_fg`` at the line pressure is taken from
  a documented saturated-steam table (IAPWS-95 / IF97 values, see
  ``SATURATED_STEAM_TABLE``) with linear interpolation; it is the boiler heat
  that must be supplied again to replace each kilogram of lost steam
  (conservative: the sensible heat of the condensate is ignored).

The result is a screening estimate for energy audits and prioritising trap
maintenance, not a measurement. See the README for the full disclaimer.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

__version__ = "0.2.0"
__all__ = [
    "ATM_BAR",
    "NAPIER_SI_CONSTANT",
    "SATURATED_STEAM_TABLE",
    "MIN_PRESSURE_BARG",
    "MAX_PRESSURE_BARG",
    "TrapLossResult",
    "BatchItem",
    "MissingDependencyError",
    "EXCEL_BANNER_TEXT",
    "EXCEL_COLUMNS",
    "latent_heat_kj_per_kg",
    "calculate_trap_loss",
    "calculate_batch",
    "load_batch_csv",
    "load_batch_excel",
    "load_batch",
    "summarize_batch",
    "format_banner",
    "format_single_result",
    "format_batch_table",
    "export_excel_report",
    "main",
]

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------

#: Standard atmospheric pressure in bar (1 atm = 101 325 Pa).
ATM_BAR = 1.01325

#: Published Napier imperial constant: lb/h per in² of orifice per psia.
NAPIER_IMPERIAL_CONSTANT = 51.43

#: SI conversion of the Napier constant: kg/h per mm² per bar absolute (Cd = 1).
#: 51.43 * 0.45359237 kg/lb * 14.5037738 psi/bar / 645.16 mm²/in²
NAPIER_SI_CONSTANT = 0.5244400493100814

#: Valid gauge-pressure range covered by the embedded saturated-steam table.
MIN_PRESSURE_BARG = 0.0
MAX_PRESSURE_BARG = 25.0

#: Default values (documented as illustrative screening defaults).
DEFAULT_DISCHARGE_COEFF = 0.70
DEFAULT_OPERATING_HOURS = 8000.0
DEFAULT_BOILER_EFFICIENCY = 0.80
DEFAULT_FUEL_LHV_MJ_PER_M3 = 36.0
DEFAULT_CURRENCY = "IRT"

MAX_HOURS_PER_YEAR = 8760.0

#: Saturated-steam latent heat of vaporisation h_fg (kJ/kg) versus ABSOLUTE
#: pressure (bar), linear interpolation between points.
#: Values computed from IAPWS-95 (CoolProp) at gauge pressures 0..25 bar(g)
#: with P_abs = P_gauge + 1.01325 bar; see DatumMark saturated steam table.
SATURATED_STEAM_TABLE: Tuple[Tuple[float, float], ...] = (
    (1.01325, 2256.5),   # 0 bar(g)
    (2.01325, 2200.9),   # 1 bar(g)
    (3.01325, 2163.0),   # 2 bar(g)
    (4.01325, 2133.0),   # 3 bar(g)
    (5.01325, 2107.7),   # 4 bar(g)
    (6.01325, 2085.5),   # 5 bar(g)
    (7.01325, 2065.5),   # 6 bar(g)
    (8.01325, 2047.2),   # 7 bar(g)
    (9.01325, 2030.3),   # 8 bar(g)
    (10.01325, 2014.4),  # 9 bar(g)
    (11.01325, 1999.4),  # 10 bar(g)
    (12.01325, 1985.2),  # 11 bar(g)
    (13.01325, 1971.7),  # 12 bar(g)
    (14.01325, 1958.7),  # 13 bar(g)
    (15.01325, 1946.2),  # 14 bar(g)
    (16.01325, 1934.2),  # 15 bar(g)
    (17.01325, 1922.6),  # 16 bar(g)
    (18.01325, 1911.3),  # 17 bar(g)
    (19.01325, 1900.3),  # 18 bar(g)
    (20.01325, 1889.7),  # 19 bar(g)
    (21.01325, 1879.3),  # 20 bar(g)
    (22.01325, 1869.1),  # 21 bar(g)
    (23.01325, 1859.2),  # 22 bar(g)
    (24.01325, 1849.4),  # 23 bar(g)
    (25.01325, 1839.9),  # 24 bar(g)
    (26.01325, 1830.5),  # 25 bar(g)
)


# --------------------------------------------------------------------------
# Validation helpers
# --------------------------------------------------------------------------


class MissingDependencyError(RuntimeError):
    """Raised when an optional Excel feature is used without ``openpyxl``."""


_OPENPYXL_HELP = (
    "this feature needs the optional 'openpyxl' package.\n"
    "  Install it with:  pip install openpyxl   "
    "(or: pip install \"steam-trap-loss-calc[excel]\")\n"
    "  For Excel input you can also save the workbook as CSV in "
    "Excel/LibreOffice and pass it with --csv."
)


def _require_openpyxl():
    """Import and return ``openpyxl`` lazily, or raise a helpful error."""
    try:
        import openpyxl  # type: ignore[import-not-found]
    except ImportError:
        raise MissingDependencyError(_OPENPYXL_HELP) from None
    return openpyxl


def _as_finite_float(name: str, value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number, got {value!r}") from None
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    return number


def _as_positive_int(name: str, value: Any) -> int:
    number = _as_finite_float(name, value)
    if number != int(number) or number < 1:
        raise ValueError(f"{name} must be a whole number >= 1, got {value!r}")
    return int(number)


def latent_heat_kj_per_kg(pressure_bar_abs: float) -> float:
    """Return saturated-steam latent heat h_fg (kJ/kg) at absolute pressure.

    Linearly interpolated from :data:`SATURATED_STEAM_TABLE`, which covers
    0..25 bar(g), i.e. 1.01325..26.01325 bar absolute.
    """
    p = _as_finite_float("pressure_bar_abs", pressure_bar_abs)
    table = SATURATED_STEAM_TABLE
    if p < table[0][0] - 1e-9 or p > table[-1][0] + 1e-9:
        low = table[0][0] - ATM_BAR
        high = table[-1][0] - ATM_BAR
        raise ValueError(
            f"pressure out of range: absolute pressure {p:.5g} bar is outside the "
            f"embedded steam table ({low:.2f} to {high:.2f} bar(g))"
        )
    if p <= table[0][0]:
        return table[0][1]
    if p >= table[-1][0]:
        return table[-1][1]
    for (p1, h1), (p2, h2) in zip(table, table[1:]):
        if p1 <= p <= p2:
            if p == p2:
                return h2
            return h1 + (h2 - h1) * (p - p1) / (p2 - p1)
    return table[-1][1]  # pragma: no cover - defensive


# --------------------------------------------------------------------------
# Result containers
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class TrapLossResult:
    """Result of one steam-trap loss calculation (all values scaled by trap_count)."""

    # inputs
    pressure_barg: float
    orifice_mm: float
    discharge_coeff: float
    operating_hours_per_year: float
    boiler_efficiency: float
    fuel_lhv_mj_per_m3: float
    trap_count: int
    currency: str

    # intermediate values
    pressure_bar_abs: float
    orifice_area_mm2: float
    latent_heat_kj_per_kg: float

    # required outputs (totals for trap_count traps)
    steam_loss_kg_per_h: float
    steam_loss_ton_per_year: float
    thermal_loss_kw: float
    energy_loss_gj_per_year: float
    fuel_waste_m3_per_year: float

    # economics (optional)
    fuel_price_per_m3: Optional[float] = None
    annual_cost: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BatchItem:
    """One row of a batch audit CSV with its calculated result."""

    tag: str
    location: str
    notes: str
    result: TrapLossResult

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "tag": self.tag,
            "location": self.location,
            "notes": self.notes,
        }
        data.update(self.result.to_dict())
        return data


# --------------------------------------------------------------------------
# Core calculation
# --------------------------------------------------------------------------


def calculate_trap_loss(
    pressure_barg: float,
    orifice_mm: float,
    discharge_coeff: float = DEFAULT_DISCHARGE_COEFF,
    operating_hours_per_year: float = DEFAULT_OPERATING_HOURS,
    boiler_efficiency: float = DEFAULT_BOILER_EFFICIENCY,
    fuel_lhv_mj_per_m3: float = DEFAULT_FUEL_LHV_MJ_PER_M3,
    fuel_price_per_m3: Optional[float] = None,
    currency: str = DEFAULT_CURRENCY,
    trap_count: int = 1,
) -> TrapLossResult:
    """Estimate the steam, energy, fuel and cost lost through failed-open traps.

    Parameters
    ----------
    pressure_barg:
        Upstream steam pressure, bar gauge (0..25 bar(g)).
    orifice_mm:
        Equivalent leak orifice (trap seat) diameter in millimetres (> 0).
    discharge_coeff:
        Discharge coefficient Cd, realistic screening range 0.6..0.9;
        default 0.70 (0 < Cd <= 1).
    operating_hours_per_year:
        Hours per year the line is under steam (0 < h <= 8760), default 8000.
    boiler_efficiency:
        Boiler (fuel-to-steam) efficiency, 0 < eff <= 1, default 0.80.
    fuel_lhv_mj_per_m3:
        Lower heating value of the fuel in MJ/m³, default 36.0 for natural gas.
    fuel_price_per_m3:
        Optional fuel price per m³ in ``currency``; if given, ``annual_cost``
        is computed = fuel_waste_m3_per_year * fuel_price_per_m3.
    currency:
        Free-text currency label (default "IRT"; also e.g. "USD", "EUR").
    trap_count:
        Number of identical failed traps (whole number >= 1, default 1); all
        loss outputs are totals for this count.

    Returns
    -------
    TrapLossResult
        Dataclass with the required outputs and intermediate values.

    Raises
    ------
    ValueError
        If any input is outside its physically valid range.
    """
    p_g = _as_finite_float("pressure_barg", pressure_barg)
    if p_g < MIN_PRESSURE_BARG or p_g > MAX_PRESSURE_BARG:
        raise ValueError(
            f"pressure_barg must be between {MIN_PRESSURE_BARG:g} and "
            f"{MAX_PRESSURE_BARG:g} bar(g), got {p_g:g}"
        )

    d_mm = _as_finite_float("orifice_mm", orifice_mm)
    if d_mm <= 0:
        raise ValueError(f"orifice_mm must be greater than 0, got {d_mm:g}")

    cd = _as_finite_float("discharge_coeff", discharge_coeff)
    if not (0.0 < cd <= 1.0):
        raise ValueError(f"discharge_coeff must be in (0, 1], got {cd:g}")

    hours = _as_finite_float("operating_hours_per_year", operating_hours_per_year)
    if not (0.0 < hours <= MAX_HOURS_PER_YEAR):
        raise ValueError(
            f"operating_hours_per_year must be in (0, {MAX_HOURS_PER_YEAR:g}], got {hours:g}"
        )

    eff = _as_finite_float("boiler_efficiency", boiler_efficiency)
    if not (0.0 < eff <= 1.0):
        raise ValueError(f"boiler_efficiency must be in (0, 1], got {eff:g}")

    lhv = _as_finite_float("fuel_lhv_mj_per_m3", fuel_lhv_mj_per_m3)
    if lhv <= 0:
        raise ValueError(f"fuel_lhv_mj_per_m3 must be greater than 0, got {lhv:g}")

    count = _as_positive_int("trap_count", trap_count)

    price: Optional[float]
    if fuel_price_per_m3 is None:
        price = None
    else:
        price = _as_finite_float("fuel_price_per_m3", fuel_price_per_m3)
        if price < 0:
            raise ValueError(f"fuel_price_per_m3 must be >= 0, got {price:g}")

    if not isinstance(currency, str) or not currency.strip():
        raise ValueError("currency must be a non-empty string")
    currency = currency.strip()

    # --- Napier choked-flow orifice equation (saturated steam) ------------
    p_abs = p_g + ATM_BAR
    area_mm2 = math.pi * d_mm * d_mm / 4.0
    steam_per_trap_kg_per_h = NAPIER_SI_CONSTANT * cd * area_mm2 * p_abs
    steam_loss_kg_per_h = steam_per_trap_kg_per_h * count

    # --- Latent heat at line pressure -------------------------------------
    h_fg = latent_heat_kj_per_kg(p_abs)

    # --- Derived losses ----------------------------------------------------
    steam_loss_ton_per_year = steam_loss_kg_per_h * hours / 1000.0
    thermal_loss_kw = steam_loss_kg_per_h * h_fg / 3600.0
    energy_loss_gj_per_year = steam_loss_kg_per_h * h_fg * hours / 1.0e6
    fuel_waste_m3_per_year = energy_loss_gj_per_year * 1000.0 / (eff * lhv)
    annual_cost = (
        fuel_waste_m3_per_year * price if price is not None else None
    )

    return TrapLossResult(
        pressure_barg=p_g,
        orifice_mm=d_mm,
        discharge_coeff=cd,
        operating_hours_per_year=hours,
        boiler_efficiency=eff,
        fuel_lhv_mj_per_m3=lhv,
        trap_count=count,
        currency=currency,
        pressure_bar_abs=p_abs,
        orifice_area_mm2=area_mm2,
        latent_heat_kj_per_kg=h_fg,
        steam_loss_kg_per_h=steam_loss_kg_per_h,
        steam_loss_ton_per_year=steam_loss_ton_per_year,
        thermal_loss_kw=thermal_loss_kw,
        energy_loss_gj_per_year=energy_loss_gj_per_year,
        fuel_waste_m3_per_year=fuel_waste_m3_per_year,
        fuel_price_per_m3=price,
        annual_cost=annual_cost,
    )


# --------------------------------------------------------------------------
# Batch CSV
# --------------------------------------------------------------------------

#: Accepted CSV column names (first name is canonical; aliases are tolerated).
_COLUMN_ALIASES = {
    "tag": ("tag", "trap", "id"),
    "location": ("location", "area", "service", "description"),
    "notes": ("notes", "note", "remark", "remarks"),
    "pressure_barg": ("pressure_barg", "pressure", "pressure_bar_g"),
    "orifice_mm": ("orifice_mm", "orifice", "orifice_diameter_mm", "seat_mm"),
    "discharge_coeff": ("discharge_coeff", "cd", "coefficient"),
    "trap_count": ("trap_count", "count", "traps"),
    "operating_hours_per_year": (
        "operating_hours_per_year",
        "hours",
        "operating_hours",
        "hours_per_year",
    ),
    "boiler_efficiency": ("boiler_efficiency", "eff", "efficiency"),
    "fuel_lhv_mj_per_m3": ("fuel_lhv_mj_per_m3", "lhv", "fuel_lhv"),
    "fuel_price_per_m3": ("fuel_price_per_m3", "price", "fuel_price"),
    "currency": ("currency",),
}


def _normalize_row(row: Mapping[str, Any]) -> Dict[str, str]:
    """Map a raw CSV row to canonical column names with stripped values."""
    lowered = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
    normalized: Dict[str, str] = {}
    for canonical, aliases in _COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in lowered and lowered[alias] is not None:
                value = str(lowered[alias]).strip()
                if value != "":
                    normalized[canonical] = value
                break
    return normalized


def _row_value(
    row: Mapping[str, str], key: str, defaults: Mapping[str, Any], default: Any
) -> Any:
    if key in row:
        return row[key]
    if key in defaults and defaults[key] is not None:
        return defaults[key]
    return default


def calculate_batch(
    rows: Iterable[Mapping[str, Any]],
    defaults: Optional[Mapping[str, Any]] = None,
) -> List[BatchItem]:
    """Calculate loss for every row of a batch audit table.

    Each row needs ``pressure_barg`` and ``orifice_mm`` (or an accepted alias).
    Optional per-row columns override ``defaults``: ``discharge_coeff``,
    ``trap_count``, ``operating_hours_per_year``, ``boiler_efficiency``,
    ``fuel_lhv_mj_per_m3``, ``fuel_price_per_m3``, ``currency``.
    """
    defaults = dict(defaults or {})
    items: List[BatchItem] = []
    for index, raw_row in enumerate(rows, start=2):  # header is line 1
        row = _normalize_row(raw_row)
        if not row:
            continue
        if "pressure_barg" not in row or "orifice_mm" not in row:
            raise ValueError(
                f"CSV row {index}: both 'pressure_barg' and 'orifice_mm' are required"
            )
        try:
            result = calculate_trap_loss(
                pressure_barg=row["pressure_barg"],
                orifice_mm=row["orifice_mm"],
                discharge_coeff=_row_value(
                    row, "discharge_coeff", defaults, DEFAULT_DISCHARGE_COEFF
                ),
                operating_hours_per_year=_row_value(
                    row, "operating_hours_per_year", defaults, DEFAULT_OPERATING_HOURS
                ),
                boiler_efficiency=_row_value(
                    row, "boiler_efficiency", defaults, DEFAULT_BOILER_EFFICIENCY
                ),
                fuel_lhv_mj_per_m3=_row_value(
                    row, "fuel_lhv_mj_per_m3", defaults, DEFAULT_FUEL_LHV_MJ_PER_M3
                ),
                fuel_price_per_m3=_row_value(row, "fuel_price_per_m3", defaults, None),
                currency=_row_value(row, "currency", defaults, DEFAULT_CURRENCY),
                trap_count=_row_value(row, "trap_count", defaults, 1),
            )
        except ValueError as exc:
            raise ValueError(f"CSV row {index}: {exc}") from None
        items.append(
            BatchItem(
                tag=row.get("tag", f"row-{index}"),
                location=row.get("location", ""),
                notes=row.get("notes", ""),
                result=result,
            )
        )
    return items


def load_batch_csv(
    csv_path: str,
    defaults: Optional[Mapping[str, Any]] = None,
) -> List[BatchItem]:
    """Read a batch audit CSV file (utf-8-sig tolerant) and calculate every row."""
    path = Path(csv_path)
    if not path.is_file():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"CSV file is empty or has no header row: {csv_path}")
        return calculate_batch(list(reader), defaults=defaults)


def load_batch_excel(
    excel_path: str,
    defaults: Optional[Mapping[str, Any]] = None,
) -> List[BatchItem]:
    """Read a batch audit Excel workbook (.xlsx/.xlsm) and calculate every row.

    The **first worksheet** is read: row 1 holds the column names (same names
    and aliases as the batch CSV: ``tag``, ``location``, ``pressure_barg``,
    ``orifice_mm``, ...) and every following non-empty row is one trap row.
    Requires the optional ``openpyxl`` package (imported lazily).
    """
    path = Path(excel_path)
    if not path.is_file():
        raise FileNotFoundError(f"Excel file not found: {excel_path}")
    openpyxl = _require_openpyxl()
    try:
        workbook = openpyxl.load_workbook(
            filename=str(path), read_only=True, data_only=True
        )
    except Exception as exc:  # openpyxl raises several unrelated types
        raise ValueError(
            f"could not open Excel workbook {excel_path}: {exc}"
        ) from None
    try:
        if not workbook.worksheets:
            raise ValueError(f"Excel workbook has no worksheets: {excel_path}")
        sheet = workbook.worksheets[0]
        rows = sheet.iter_rows(values_only=True)
        try:
            header_row = next(rows)
        except StopIteration:
            raise ValueError(
                f"Excel file is empty or has no header row: {excel_path}"
            ) from None
        headers = ["" if h is None else str(h).strip() for h in header_row]
        records: List[Dict[str, Any]] = []
        for raw in rows:
            if raw is None:
                continue
            record: Dict[str, Any] = {}
            for index, header in enumerate(headers):
                if not header:
                    continue
                value = raw[index] if index < len(raw) else None
                if value is not None:
                    record[header] = value
            if any(str(v).strip() != "" for v in record.values()):
                records.append(record)
        return calculate_batch(records, defaults=defaults)
    finally:
        workbook.close()


_EXCEL_INPUT_SUFFIXES = (".xlsx", ".xlsm")
_LEGACY_EXCEL_SUFFIXES = (".xls",)


def load_batch(
    path: str,
    defaults: Optional[Mapping[str, Any]] = None,
) -> List[BatchItem]:
    """Load a batch audit table from CSV or Excel, chosen by file suffix.

    ``.xlsx`` / ``.xlsm`` files are read with :func:`load_batch_excel`
    (needs optional ``openpyxl``); any other path is read as CSV with
    :func:`load_batch_csv`. Legacy ``.xls`` workbooks get a clear message.
    """
    suffix = Path(path).suffix.lower()
    if suffix in _EXCEL_INPUT_SUFFIXES:
        return load_batch_excel(path, defaults=defaults)
    if suffix in _LEGACY_EXCEL_SUFFIXES:
        raise ValueError(
            f"legacy .xls workbooks are not supported: {path}. "
            "Save the file as .xlsx (or .csv) and run it again."
        )
    return load_batch_csv(path, defaults=defaults)


def summarize_batch(items: Sequence[BatchItem]) -> Dict[str, Any]:
    """Aggregate a batch into facility totals (cost summed where price is known)."""
    total_traps = sum(item.result.trap_count for item in items)
    totals: Dict[str, Any] = {
        "rows": len(items),
        "trap_count": total_traps,
        "steam_loss_kg_per_h": sum(i.result.steam_loss_kg_per_h for i in items),
        "steam_loss_ton_per_year": sum(i.result.steam_loss_ton_per_year for i in items),
        "thermal_loss_kw": sum(i.result.thermal_loss_kw for i in items),
        "energy_loss_gj_per_year": sum(i.result.energy_loss_gj_per_year for i in items),
        "fuel_waste_m3_per_year": sum(i.result.fuel_waste_m3_per_year for i in items),
        "annual_cost": None,
        "currency": None,
    }
    priced = [i.result for i in items if i.result.annual_cost is not None]
    if priced:
        totals["annual_cost"] = sum(r.annual_cost for r in priced if r.annual_cost is not None)
        totals["currency"] = priced[0].currency
        totals["priced_rows"] = len(priced)
    return totals


# --------------------------------------------------------------------------
# Formatting (CLI)
# --------------------------------------------------------------------------


def _fmt(value: float, digits: int = 2) -> str:
    return f"{value:,.{digits}f}"


def _fmt_price(value: float) -> str:
    """Format a unit price without dropping decimals on small values.

    Uses up to 4 decimal places without trailing zeros: 1500 -> "1,500",
    0.35 -> "0.35", 0.125 -> "0.125".
    """
    text = f"{value:,.4f}".rstrip("0").rstrip(".")
    return text or "0"


def format_banner() -> str:
    """Branded executive banner shown above human-readable CLI reports."""
    heavy = "═" * 70
    light = "─" * 70
    lines = [
        heavy,
        "  ◈ BH  ·  EnergyPilot AI  ·  Industrial Steam Audit",
        f"  Steam Trap Loss Calculator  v{__version__}  ·  babakhadidi.ir",
        light,
        "  ṁ steam flow [kg/h]   η boiler efficiency   Q thermal loss [kW]",
        "  h_fg latent heat [kJ/kg]   Δ loss   Cd discharge coefficient",
        heavy,
    ]
    return "\n".join(lines)


def format_single_result(result: TrapLossResult) -> str:
    """Human-readable report for one calculation."""
    lines = [
        "Steam Trap Loss Estimate (screening calculation - illustrative defaults)",
        "=" * 68,
        f"Pressure              : {result.pressure_barg:.2f} bar(g)  "
        f"({result.pressure_bar_abs:.4f} bar absolute)",
        f"Leak orifice diameter : {result.orifice_mm:.2f} mm  "
        f"({result.orifice_area_mm2:.3f} mm2)",
        f"Discharge coefficient : {result.discharge_coeff:.2f}",
        f"Traps (identical)     : {result.trap_count}",
        f"Operating hours       : {_fmt(result.operating_hours_per_year, 0)} h/yr",
        f"Boiler efficiency     : {result.boiler_efficiency * 100:.1f} %",
        f"Fuel LHV              : {result.fuel_lhv_mj_per_m3:.2f} MJ/m3",
        f"Latent heat h_fg      : {result.latent_heat_kj_per_kg:.1f} kJ/kg",
        "-" * 68,
        f"Steam loss            : {_fmt(result.steam_loss_kg_per_h)} kg/h",
        f"Annual steam loss     : {_fmt(result.steam_loss_ton_per_year, 1)} ton/yr",
        f"Thermal loss          : {_fmt(result.thermal_loss_kw)} kW",
        f"Annual energy loss    : {_fmt(result.energy_loss_gj_per_year, 1)} GJ/yr",
        f"Fuel waste            : {_fmt(result.fuel_waste_m3_per_year, 0)} m3/yr",
    ]
    if result.annual_cost is not None and result.fuel_price_per_m3 is not None:
        cost_digits = 2 if abs(result.annual_cost) < 100 else 0
        lines.append(
            f"Annual cost           : {_fmt(result.annual_cost, cost_digits)} {result.currency}/yr"
            f"  (at {_fmt_price(result.fuel_price_per_m3)} {result.currency}/m3)"
        )
    else:
        lines.append("Annual cost           : not calculated (no --price given)")
    lines.append("-" * 68)
    lines.append(
        "Estimate only: Napier choked-flow equation, dry saturated steam, fully "
        "open trap. Verify Cd and orifice size against the trap data sheet."
    )
    return "\n".join(lines)


def format_batch_table(items: Sequence[BatchItem]) -> str:
    """Neat fixed-width table plus facility totals for a batch audit."""
    if not items:
        return "No rows to report."
    headers = [
        "Tag",
        "Location",
        "bar(g)",
        "mm",
        "Traps",
        "kg/h",
        "ton/yr",
        "kW",
        "GJ/yr",
        "m3/yr",
        "Cost/yr",
    ]
    rows: List[List[str]] = []
    for item in items:
        r = item.result
        cost = (
            f"{_fmt(r.annual_cost, 0)} {r.currency}"
            if r.annual_cost is not None
            else "-"
        )
        rows.append(
            [
                item.tag,
                item.location,
                f"{r.pressure_barg:.2f}",
                f"{r.orifice_mm:.2f}",
                str(r.trap_count),
                _fmt(r.steam_loss_kg_per_h, 2),
                _fmt(r.steam_loss_ton_per_year, 1),
                _fmt(r.thermal_loss_kw, 2),
                _fmt(r.energy_loss_gj_per_year, 1),
                _fmt(r.fuel_waste_m3_per_year, 0),
                cost,
            ]
        )

    totals = summarize_batch(items)
    total_cost = (
        f"{_fmt(totals['annual_cost'], 0)} {totals['currency']}"
        if totals["annual_cost"] is not None
        else "-"
    )
    total_row = [
        "TOTAL",
        f"{totals['rows']} rows",
        "",
        "",
        str(totals["trap_count"]),
        _fmt(totals["steam_loss_kg_per_h"], 2),
        _fmt(totals["steam_loss_ton_per_year"], 1),
        _fmt(totals["thermal_loss_kw"], 2),
        _fmt(totals["energy_loss_gj_per_year"], 1),
        _fmt(totals["fuel_waste_m3_per_year"], 0),
        total_cost,
    ]

    # Auto-size the Location column, cap so the table stays readable.
    loc_width = min(
        max([len("Location")] + [len(row[1]) for row in rows] + [len(total_row[1])]),
        32,
    )
    widths = [max(len(h), len(total_row[i])) for i, h in enumerate(headers)]
    widths[1] = loc_width
    for row in rows:
        for i, cell in enumerate(row):
            if i == 1 and len(cell) > loc_width:
                row[i] = cell[: loc_width - 1] + "."
            widths[i] = max(widths[i], len(row[i]))

    def _line(cells: Sequence[str]) -> str:
        parts = []
        for i, cell in enumerate(cells):
            if i in (0, 1):
                parts.append(cell.ljust(widths[i]))
            else:
                parts.append(cell.rjust(widths[i]))
        return "  ".join(parts).rstrip()

    separator = "-" * len(_line(total_row))
    out = [
        "Steam Trap Batch Audit (illustrative screening calculation)",
        "=" * len(_line(total_row)),
        _line(headers),
        separator,
    ]
    out.extend(_line(row) for row in rows)
    out.append(separator)
    out.append(_line(total_row))
    out.append(separator)
    out.append(
        "TOTAL facility waste: "
        f"{_fmt(totals['steam_loss_ton_per_year'], 1)} ton steam/yr | "
        f"{_fmt(totals['thermal_loss_kw'], 1)} kW | "
        f"{_fmt(totals['energy_loss_gj_per_year'], 1)} GJ/yr | "
        f"{_fmt(totals['fuel_waste_m3_per_year'], 0)} m3 fuel/yr"
        + (
            f" | {_fmt(totals['annual_cost'], 0)} {totals['currency']}/yr"
            if totals["annual_cost"] is not None
            else ""
        )
    )
    if totals["annual_cost"] is not None and totals.get("priced_rows", 0) < len(items):
        out.append(
            "Note: cost total includes only rows with a fuel price; other rows "
            "show '-' in Cost/yr."
        )
    out.append(
        "Estimate only: Napier choked-flow equation, dry saturated steam, fully "
        "open traps."
    )
    return "\n".join(out)


# --------------------------------------------------------------------------
# Excel report output (.xlsx, optional openpyxl)
# --------------------------------------------------------------------------

EXCEL_BANNER_TEXT = "BH | Babak Hadidi — EnergyPilot AI | babakhadidi.ir"
EXCEL_TAGLINE = "Babak Hadidi | From Energy Bill to Board Decision"
EXCEL_COLUMNS: Tuple[str, ...] = (
    "Tag",
    "Location",
    "Pressure bar(g)",
    "Orifice mm",
    "Cd",
    "Count",
    "Hours/yr",
    "h_fg kJ/kg",
    "Steam kg/h",
    "Steam ton/yr",
    "Thermal kW",
    "Energy GJ/yr",
    "Fuel Waste m3/yr",
    "Annual Cost",
)
EXCEL_LINKS: Tuple[Tuple[str, str], ...] = (
    ("Website — Babak Hadidi", "https://babakhadidi.ir/"),
    (
        "Steam trap article (FA)",
        "https://babakhadidi.ir/%d8%aa%d9%84%d9%87-%d8%a8%d8%ae%d8%a7%d8%b1-%d8%ae%d8%b1%d8%a7%d8%a8/",
    ),
    ("GitHub repository", "https://github.com/babakhadidi/steam-trap-loss-calc"),
    (
        "Energy tools page (FA)",
        "https://babakhadidi.ir/%D8%A7%D8%A8%D8%B2%D8%A7%D8%B1%D9%87%D8%A7%DB%8C-%D8%A7%D9%86%D8%B1%DA%98%DB%8C/",
    ),
    ("Email", "mailto:B.hadidi@gmail.com"),
)


def export_excel_report(
    items: Sequence[BatchItem],
    path: str,
    totals: Optional[Mapping[str, Any]] = None,
) -> Path:
    """Write a branded two-sheet Excel report (.xlsx) for the given rows.

    * Sheet 1 ``Loss Breakdown`` — the full loss breakdown of every trap row
      (a single row is fine, e.g. a single-trap calculation) under a brand
      banner, a dark-teal header row, alternating warm-cream rows and a bold
      TOTAL row built from live Excel ``SUM(...)`` formulas.
    * Sheet 2 ``Summary & Basis`` — total facility losses, the exact
      equations and screening assumptions behind them, and the verified links.

    Requires the optional ``openpyxl`` package (imported lazily). Returns the
    path written.
    """
    openpyxl = _require_openpyxl()
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    item_list = list(items)
    if not item_list:
        raise ValueError("no calculation rows to write to the Excel report")
    if totals is None:
        totals = summarize_batch(item_list)

    out_path = Path(path)
    if out_path.parent and str(out_path.parent) not in ("", "."):
        out_path.parent.mkdir(parents=True, exist_ok=True)

    teal, gold, orange = "0B3238", "E5A93B", "D95D24"
    cream, border_c, ink, muted, white = "F6F2EA", "D7CFC0", "14343A", "5B6B6E", "FFFFFF"

    fill_teal = PatternFill("solid", fgColor=teal)
    fill_cream = PatternFill("solid", fgColor=cream)
    fill_white = PatternFill("solid", fgColor=white)
    thin = Side(style="thin", color=border_c)
    border_cell = Border(left=thin, right=thin, top=thin, bottom=thin)
    border_total = Border(
        top=Side(style="medium", color=orange), bottom=Side(style="thin", color=border_c)
    )

    workbook = openpyxl.Workbook()

    # ------------------------------------------------------------------
    # Sheet 1 — Loss Breakdown
    # ------------------------------------------------------------------
    ws = workbook.active
    ws.title = "Loss Breakdown"
    ws.sheet_properties.tabColor = teal

    n = len(item_list)
    ncols = len(EXCEL_COLUMNS)
    last_col = get_column_letter(ncols)
    header_row = 5
    first_data_row = 6
    last_data_row = first_data_row + n - 1
    total_row = last_data_row + 1
    note_row = total_row + 2
    brand_row = total_row + 3

    # Row 1: brand banner
    ws.merge_cells(f"A1:{last_col}1")
    banner = ws.cell(row=1, column=1, value=EXCEL_BANNER_TEXT)
    banner.font = Font(size=16, bold=True, color=white)
    banner.fill = fill_teal
    banner.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    for col in range(2, ncols + 1):
        ws.cell(row=1, column=col).fill = fill_teal
    ws.row_dimensions[1].height = 32

    ws.merge_cells(f"A2:{last_col}2")
    title = ws.cell(row=2, column=1, value="Steam Trap Loss Report — Loss Breakdown")
    title.font = Font(size=13, bold=True, color=teal)
    title.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 22

    currency_label = totals.get("currency") or item_list[0].result.currency
    trap_total = totals.get("trap_count") or sum(i.result.trap_count for i in item_list)
    subtitle = (
        f"EnergyPilot AI · Industrial Steam Audit  ·  {n} row(s)  ·  "
        f"{trap_total} trap(s)  ·  currency: {currency_label}  ·  v{__version__}"
    )
    ws.merge_cells(f"A3:{last_col}3")
    subtitle_cell = ws.cell(row=3, column=1, value=subtitle)
    subtitle_cell.font = Font(size=9, italic=True, color=muted)
    subtitle_cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[4].height = 6

    # Header row: dark teal with gold labels
    for col, label in enumerate(EXCEL_COLUMNS, start=1):
        cell = ws.cell(row=header_row, column=col, value=label)
        cell.font = Font(size=10, bold=True, color=gold)
        cell.fill = fill_teal
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(bottom=Side(style="medium", color=orange))
    ws.row_dimensions[header_row].height = 30

    number_formats = {
        3: "0.00", 4: "0.00", 5: "0.00", 6: "#,##0", 7: "#,##0", 8: "#,##0.0",
        9: "#,##0.00", 10: "#,##0.0", 11: "#,##0.00", 12: "#,##0.0", 13: "#,##0",
    }

    for idx, item in enumerate(item_list):
        r = first_data_row + idx
        rr = item.result
        row_fill = fill_cream if idx % 2 == 1 else fill_white
        if rr.annual_cost is None:
            cost_value: Any = "—"
            cost_fmt = "General"
        else:
            cost_value = rr.annual_cost
            cost_fmt = "#,##0.00" if abs(rr.annual_cost) < 100 else "#,##0"
        values: List[Any] = [
            item.tag,
            item.location,
            rr.pressure_barg,
            rr.orifice_mm,
            rr.discharge_coeff,
            rr.trap_count,
            rr.operating_hours_per_year,
            rr.latent_heat_kj_per_kg,
            rr.steam_loss_kg_per_h,
            rr.steam_loss_ton_per_year,
            rr.thermal_loss_kw,
            rr.energy_loss_gj_per_year,
            rr.fuel_waste_m3_per_year,
            cost_value,
        ]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=r, column=col, value=value)
            cell.fill = row_fill
            cell.border = border_cell
            cell.font = Font(size=10, color=ink, bold=(col == 1))
            if col in (1, 2):
                cell.alignment = Alignment(horizontal="left", vertical="center")
            elif col == ncols:
                cell.alignment = Alignment(horizontal="right", vertical="center")
                if isinstance(value, (int, float)):
                    cell.number_format = cost_fmt
            else:
                cell.alignment = Alignment(horizontal="right", vertical="center")
                cell.number_format = number_formats[col]

    # TOTAL row: bold, dark teal, live SUM(...) formulas
    total_values: Dict[int, Any] = {
        1: "TOTAL",
        2: f"{n} row(s) · {trap_total} trap(s)",
        6: f"=SUM(F{first_data_row}:F{last_data_row})",
        9: f"=SUM(I{first_data_row}:I{last_data_row})",
        10: f"=SUM(J{first_data_row}:J{last_data_row})",
        11: f"=SUM(K{first_data_row}:K{last_data_row})",
        12: f"=SUM(L{first_data_row}:L{last_data_row})",
        13: f"=SUM(M{first_data_row}:M{last_data_row})",
    }
    total_cost = totals.get("annual_cost")
    if total_cost is not None:
        total_values[14] = f"=SUM(N{first_data_row}:N{last_data_row})"
    else:
        total_values[14] = "not priced"

    for col in range(1, ncols + 1):
        cell = ws.cell(row=total_row, column=col, value=total_values.get(col))
        cell.font = Font(size=10, bold=True, color=gold)
        cell.fill = fill_teal
        cell.border = border_total
        if col in (1, 2):
            cell.alignment = Alignment(horizontal="left", vertical="center")
        elif col == ncols:
            cell.alignment = Alignment(horizontal="right", vertical="center")
            if total_cost is not None:
                cell.number_format = "#,##0.00" if abs(total_cost) < 100 else "#,##0"
        else:
            cell.alignment = Alignment(horizontal="right", vertical="center")
            if col in number_formats:
                cell.number_format = number_formats[col]
    ws.row_dimensions[total_row].height = 22

    ws.merge_cells(f"A{note_row}:{last_col}{note_row}")
    note = ws.cell(
        row=note_row,
        column=1,
        value=(
            "Estimate only: Napier choked-flow orifice equation for dry saturated steam "
            "(IAPWS-95 h_fg), fully failed-open traps. Verify Cd and orifice diameter "
            "against the manufacturer's data sheet. See the 'Summary & Basis' sheet "
            "for the exact equations, assumptions and links."
        ),
    )
    note.font = Font(size=9, italic=True, color=muted)
    note.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
    ws.row_dimensions[note_row].height = 28

    ws.merge_cells(f"A{brand_row}:{last_col}{brand_row}")
    brand = ws.cell(
        row=brand_row,
        column=1,
        value=(
            f"{EXCEL_TAGLINE}  ·  https://babakhadidi.ir/  ·  B.hadidi@gmail.com  ·  "
            "https://github.com/babakhadidi/steam-trap-loss-calc"
        ),
    )
    brand.font = Font(size=9, bold=True, color=teal)
    brand.alignment = Alignment(horizontal="left", vertical="center", indent=1)

    column_widths = {
        "A": 12, "B": 26, "C": 14, "D": 12, "E": 8, "F": 8, "G": 10, "H": 11,
        "I": 12, "J": 12, "K": 11, "L": 12, "M": 15, "N": 18,
    }
    for col_letter, width in column_widths.items():
        ws.column_dimensions[col_letter].width = width
    ws.freeze_panes = f"A{first_data_row}"
    ws.auto_filter.ref = f"A{header_row}:{last_col}{last_data_row}"
    ws.page_setup.orientation = "landscape"

    # ------------------------------------------------------------------
    # Sheet 2 — Summary & Basis
    # ------------------------------------------------------------------
    ws2 = workbook.create_sheet("Summary & Basis")
    ws2.sheet_properties.tabColor = gold
    ws2.column_dimensions["A"].width = 46
    ws2.column_dimensions["B"].width = 78
    ws2.column_dimensions["C"].width = 24

    ws2.merge_cells("A1:C1")
    banner2 = ws2.cell(row=1, column=1, value=EXCEL_BANNER_TEXT)
    banner2.font = Font(size=16, bold=True, color=white)
    banner2.fill = fill_teal
    banner2.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    for col in (2, 3):
        ws2.cell(row=1, column=col).fill = fill_teal
    ws2.row_dimensions[1].height = 32

    ws2.merge_cells("A2:C2")
    title2 = ws2.cell(row=2, column=1, value="Summary & Basis — Total Facility Losses, Equations & Assumptions")
    title2.font = Font(size=13, bold=True, color=teal)
    title2.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws2.row_dimensions[2].height = 22

    row = 4

    def _section(text: str) -> None:
        nonlocal row
        ws2.merge_cells(f"A{row}:C{row}")
        cell = ws2.cell(row=row, column=1, value=text)
        cell.font = Font(size=11, bold=True, color=teal)
        cell.fill = fill_cream
        cell.border = Border(bottom=Side(style="medium", color=orange))
        cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws2.row_dimensions[row].height = 20
        row += 1

    def _kv(label: str, value: Any, unit: str = "", number_format: Optional[str] = None, bold: bool = False) -> None:
        nonlocal row
        a = ws2.cell(row=row, column=1, value=label)
        b = ws2.cell(row=row, column=2, value=value)
        c = ws2.cell(row=row, column=3, value=unit)
        a.font = Font(size=10, color=ink, bold=bold)
        b.font = Font(size=10, color=ink, bold=bold)
        c.font = Font(size=10, color=muted)
        a.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
        b.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        c.alignment = Alignment(horizontal="left", vertical="center")
        if number_format and isinstance(value, (int, float)):
            b.number_format = number_format
        row += 1

    def _note(text: str, *, bold: bool = False, color: Optional[str] = None, size: int = 10, italic: bool = False) -> None:
        nonlocal row
        ws2.merge_cells(f"A{row}:C{row}")
        cell = ws2.cell(row=row, column=1, value=text)
        cell.font = Font(size=size, bold=bold, italic=italic, color=color or ink)
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
        row += 1

    _section("TOTAL FACILITY LOSSES")
    _kv("Traps in audit", totals.get("trap_count", 0), "traps", "#,##0")
    _kv("Rows in audit", totals.get("rows", n), "rows", "#,##0")
    _kv("Steam loss", totals["steam_loss_kg_per_h"], "kg/h", "#,##0.00", bold=True)
    _kv("Annual steam loss", totals["steam_loss_ton_per_year"], "ton/yr", "#,##0.0", bold=True)
    _kv("Thermal loss", totals["thermal_loss_kw"], "kW", "#,##0.00", bold=True)
    _kv("Annual energy loss", totals["energy_loss_gj_per_year"], "GJ/yr", "#,##0.0", bold=True)
    _kv("Fuel waste", totals["fuel_waste_m3_per_year"], "m³/yr (at boiler efficiency × fuel LHV)", "#,##0", bold=True)
    if total_cost is not None:
        _kv(
            "Annual cost",
            total_cost,
            f"{totals.get('currency')}/yr (at the fuel price given)",
            "#,##0.00" if abs(total_cost) < 100 else "#,##0",
            bold=True,
        )
    else:
        _kv("Annual cost", "not priced — no fuel price was given", "—")
    row += 1

    _section("ENGINEERING BASIS — EQUATIONS (as implemented in steam_trap_loss.py)")
    _kv("Eq. 1 — Steam loss (Napier choked-flow orifice, SI)", "ṁ [kg/h] = 0.52444 × Cd × A [mm²] × P_abs [bar]", "Steam kg/h")
    _kv("Eq. 1 — geometry", "A = π × d² / 4 (mm²)   ·   P_abs = P_barg + 1.01325 bar", "—")
    _kv("SI Napier constant", "0.5244400493100814 kg/h per mm² per bar abs (Cd = 1)  ←  51.43 lb/h per in² per psia", "constant")
    _kv("h_fg — Latent heat of vaporisation", "IAPWS-95 saturated-steam table, 0–25 bar(g), linear interpolation (2256.5 → 1830.5 kJ/kg)", "h_fg kJ/kg")
    _kv("Eq. 2 — Thermal & annual energy loss", "Q [kW] = ṁ × h_fg / 3600   ·   E [GJ/yr] = ṁ × h_fg × hours / 10⁶", "Thermal kW · Energy GJ/yr")
    _kv("Eq. 3 — Fuel waste (boiler efficiency η_boiler)", "V_fuel [m³/yr] = E × 1000 / (η_boiler × LHV [MJ/m³])", "Fuel Waste m3/yr")
    _kv("Eq. 3 — Annual cost", "Annual cost = V_fuel × fuel price per m³", "Annual Cost")
    row += 1

    _section("SCREENING ASSUMPTIONS & LIMITS")
    _note("• Dry saturated steam; superheated steam is less dense and leaks slightly less.")
    _note("• Choked flow — valid while the downstream absolute pressure is below about 58% of the upstream absolute pressure (always true discharging to atmosphere; check high-back-pressure condensate return systems). Below roughly 1 bar(g) the flow may no longer be choked.")
    _note("• A fully failed-open trap passing its full seat/orifice area; a partly leaking trap passes a fraction of this.")
    _note("• Defaults are illustrative screening values: Cd = 0.70, 8000 h/yr, η_boiler = 0.80, natural gas LHV = 36.0 MJ/m³ — replace them with trap data-sheet, measured operating hours, boiler efficiency and local fuel price.")
    row += 1

    _section("DISCLAIMER")
    _note("Screening estimate for energy audits and maintenance prioritisation — not a measurement or a design calculation. Verify orifice size and discharge coefficient against the trap manufacturer's data.")
    row += 1

    _section("VERIFIED LINKS")
    for label, url in EXCEL_LINKS:
        a = ws2.cell(row=row, column=1, value=label)
        b = ws2.cell(row=row, column=2, value=url)
        a.font = Font(size=10, color=ink)
        b.font = Font(size=10, color="0563C1", underline="single")
        b.hyperlink = url
        a.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        b.alignment = Alignment(horizontal="left", vertical="center")
        row += 1
    row += 1
    _note(f"{EXCEL_TAGLINE}  ·  Babak Hadidi  ·  B.hadidi@gmail.com", bold=True, color=teal)

    workbook.save(str(out_path))
    workbook.close()
    return out_path


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="steam-trap-loss",
        description=(
            "Estimate steam, thermal energy, fuel and cost losses through "
            "failed-open steam traps (Napier orifice equation, saturated steam)."
        ),
        epilog=(
            "Examples:\n"
            "  python3 steam_trap_loss.py --pressure 7 --orifice 3 --price 1500 --currency IRT\n"
            "  python3 steam_trap_loss.py --pressure 10 --orifice 4 --count 2 --json\n"
            "  python3 steam_trap_loss.py --csv examples/sample_audit.csv --price 1500\n"
            "  python3 steam_trap_loss.py --excel examples/sample_audit.xlsx --price 1500\n"
            "  python3 steam_trap_loss.py --csv examples/sample_audit.csv --price 1500 --out-excel report.xlsx\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--pressure", type=float, metavar="BARG",
                        help="upstream steam pressure in bar gauge (0..25)")
    parser.add_argument("--orifice", type=float, metavar="MM",
                        help="equivalent leak orifice (trap seat) diameter, mm")
    parser.add_argument("--cd", type=float, default=DEFAULT_DISCHARGE_COEFF,
                        help="discharge coefficient (default: 0.70)")
    parser.add_argument("--hours", type=float, default=DEFAULT_OPERATING_HOURS,
                        help="operating hours per year (default: 8000)")
    parser.add_argument("--eff", "--boiler-efficiency", dest="eff", type=float,
                        default=DEFAULT_BOILER_EFFICIENCY,
                        help="boiler efficiency 0-1 (default: 0.80)")
    parser.add_argument("--lhv", "--fuel-lhv", dest="lhv", type=float,
                        default=DEFAULT_FUEL_LHV_MJ_PER_M3,
                        help="fuel LHV in MJ/m3 (default: 36.0, natural gas)")
    parser.add_argument("--price", type=float, default=None, metavar="PRICE",
                        help="fuel price per m3 (optional; enables annual cost)")
    parser.add_argument("--currency", default=DEFAULT_CURRENCY,
                        help="currency label for the cost (default: IRT)")
    parser.add_argument("--count", type=int, default=1, metavar="N",
                        help="number of identical traps (default: 1)")
    parser.add_argument("--csv", metavar="PATH", default=None,
                        help="batch audit file: CSV (or an .xlsx/.xlsm workbook, auto-detected; "
                             "e.g. examples/sample_audit.csv)")
    parser.add_argument("--excel", metavar="PATH", default=None,
                        help="batch audit Excel workbook (.xlsx/.xlsm; first sheet, header row "
                             "in row 1; needs the optional openpyxl package)")
    parser.add_argument("--out-excel", dest="out_excel", metavar="PATH", default=None,
                        help="also write a branded Excel report (.xlsx: 'Loss Breakdown' with "
                             "SUM totals + 'Summary & Basis'; needs the optional openpyxl package)")
    parser.add_argument("--json", action="store_true",
                        help="print machine-readable JSON instead of a table")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    # Windows consoles and pipes default to cp1252 (or cp437/cp1256) which cannot
    # encode the Unicode glyphs used by the CLI banner/table (═, ◈, ṁ, η, Δ).
    # Force UTF-8 on both streams so output never crashes with UnicodeEncodeError.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.csv and args.excel:
        parser.error("use either --csv or --excel, not both")

    defaults: Dict[str, Any] = {
        "discharge_coeff": args.cd,
        "operating_hours_per_year": args.hours,
        "boiler_efficiency": args.eff,
        "fuel_lhv_mj_per_m3": args.lhv,
        "fuel_price_per_m3": args.price,
        "currency": args.currency,
        "trap_count": args.count,
    }

    out_written: Optional[Path] = None
    try:
        source = args.excel or args.csv
        if source:
            items = load_batch(source, defaults=defaults)
            totals = summarize_batch(items)
            if args.out_excel:
                out_written = export_excel_report(items, args.out_excel, totals=totals)
            if args.json:
                payload = {
                    "items": [item.to_dict() for item in items],
                    "totals": totals,
                }
                print(json.dumps(payload, indent=2, ensure_ascii=False))
            else:
                print(format_banner())
                print()
                print(format_batch_table(items))
                if out_written is not None:
                    print(format_excel_written(out_written))
            return 0

        if args.pressure is None or args.orifice is None:
            parser.error("either --csv / --excel, or both --pressure and --orifice are required")

        result = calculate_trap_loss(
            pressure_barg=args.pressure,
            orifice_mm=args.orifice,
            discharge_coeff=args.cd,
            operating_hours_per_year=args.hours,
            boiler_efficiency=args.eff,
            fuel_lhv_mj_per_m3=args.lhv,
            fuel_price_per_m3=args.price,
            currency=args.currency,
            trap_count=args.count,
        )
        if args.out_excel:
            single_item = BatchItem(
                tag="TRAP-01",
                location="Single trap calculation",
                notes="Single-trap screening calculation",
                result=result,
            )
            out_written = export_excel_report([single_item], args.out_excel)
        if args.json:
            print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
        else:
            print(format_banner())
            print()
            print(format_single_result(result))
            if out_written is not None:
                print(format_excel_written(out_written))
        return 0
    except MissingDependencyError as exc:
        print(f"Excel support unavailable: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


def format_excel_written(path: Path) -> str:
    """One-line confirmation printed after a workbook report is written."""
    return (
        f"\nExcel report written: {path}  "
        "(sheets: 'Loss Breakdown' with SUM totals, 'Summary & Basis')"
    )


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
