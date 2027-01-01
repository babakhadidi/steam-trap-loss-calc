# steam-trap-loss-calc

**Steam trap leak loss, fuel waste & annual cost calculator — Interactive Web UI + Python CLI/API + Excel I/O.**
The core calculator is zero-dependency (Python 3.9+ standard library only); the optional Excel `.xlsx` input / report output uses `openpyxl`. Open-source, MIT licensed.

Includes a single-file engineering dashboard (**[`web/index.html`](web/index.html)**) that opens straight in any browser — no build step, no server, no external assets.

Part of the upcoming **EnergyPilot AI Open-Source Toolkit** (`energypilot-toolkit`)
by [Babak Hadidi](https://babakhadidi.ir/).

A steam trap that fails open is a silent, continuous hole in a plant's steam
and fuel budget. This tool turns two numbers every trap already has — line
pressure and trap seat/orifice diameter — into steam loss (kg/h, t/yr),
thermal loss (kW, GJ/yr), fuel waste (m³/yr) and annual cost, for one trap or
an entire trap survey from a CSV or Excel file — and writes a branded Excel
report of the loss breakdown.

---

## English

### What it calculates

| Output | Unit | Notes |
|---|---|---|
| `steam_loss_kg_per_h` | kg/h | Choked steam flow through the leak orifice |
| `steam_loss_ton_per_year` | t/yr | `kg/h × operating hours / 1000` |
| `thermal_loss_kw` | kW | `steam loss × h_fg / 3600` |
| `energy_loss_gj_per_year` | GJ/yr | `steam loss × h_fg × hours / 10⁶` |
| `fuel_waste_m3_per_year` | m³/yr | `energy loss / (boiler efficiency × fuel LHV)` |
| `annual_cost` | currency/yr | Only when `fuel_price_per_m3` is supplied |

All loss outputs are totals for `trap_count` identical traps (default `1`).

### Interactive Web UI (`web/index.html`) — zero build, one file

Open **[`web/index.html`](web/index.html)** straight in any browser (double-click it, drag it into a tab, or host it on any static server). No install, no build step, no external images, fonts or libraries — HTML, CSS, JS and SVG are all inline.

![Steam Trap Loss Calculator — interactive Web UI](docs/web-ui.png)

| What you get | Details |
|---|---|
| **Live SVG trap schematic** | An analog dial pressure gauge whose needle follows `pressure_barg` (0–25 bar(g)), a cut-away trap body whose seat nozzle scales with `orifice_mm`, and an animated glowing blow-through plume into the condensate return header whose intensity follows the computed `kg/h` loss — annotated with `P₁`, `ṁ [kg/h]`, `h_fg [kJ/kg]`, `η_boiler`, `Q [kW]`. |
| **4-KPI readout strip** | Steam loss (kg/h & t/yr) · Thermal loss (kW & GJ/yr) · Fuel waste (m³/yr) · Annual cost (currency/yr). |
| **Orifice sensitivity chart** | Live SVG bar chart comparing **3 mm / 5 mm / 8 mm** seat orifices — steam loss and annual cost at your current pressure, efficiency, price and currency; the current selection is framed in gold. |
| **Calculation basis** | A collapsible box printing the exact substituted numbers for Eq. 1, Eq. 2 and Eq. 3 as you move a control. |
| **Batch audit mode** | Load the built-in 5-trap illustrative survey (`ST-01 … ST-05`, the same rows as `examples/sample_audit.csv`), drag-and-drop your own `.csv`, sort the engineering table by any column, read the total row, and **Export CSV** or **Export Excel (.xls)**. |

The page embeds the **same** 26-point IAPWS-95 `h_fg` table and SI Napier constant as `steam_trap_loss.py`, so the dashboard and the CLI return identical numbers for identical inputs.

**Export Excel (.xls) in the browser** builds a zero-dependency Excel-compatible SpreadsheetML workbook: banner `BH | Babak Hadidi — EnergyPilot AI | babakhadidi.ir`, the full loss-breakdown table, a live `SUM()` total row, plus a `Summary & Basis` sheet with the equations, assumptions and links. It opens straight in Microsoft Excel (Excel may ask once to confirm the file format — choose **Yes**). With no audit loaded, both export buttons export the current single-trap calculation.

> `.xlsx` files are not parsed inside the browser: save the first sheet as CSV and upload it, or use the Python CLI below (`--excel` / `--out-excel`, needs `openpyxl`).

Preview without cloning: `https://htmlpreview.github.io/?https://github.com/babakhadidi/steam-trap-loss-calc/blob/main/web/index.html`. To publish it as a site, host `web/` on any static host or GitHub Pages (for branch-based Pages, place the file in `docs/index.html` and choose *Settings → Pages → main / `/docs`*).

### Calculation basis at a glance

| Step | Equation | Gives |
|---|---|---|
| 1 · Steam loss | `ṁ [kg/h] = 0.52444 × Cd × A [mm²] × P_abs [bar]`, `A = π × d² / 4`, `P_abs = P_barg + 1.01325` | `steam_loss_kg_per_h`, `steam_loss_ton_per_year` |
| 2 · Latent heat | `h_fg [kJ/kg]` from the embedded IAPWS-95 saturated-steam table (0–25 bar(g)), linear interpolation | `latent_heat_kj_per_kg` |
| 3 · Thermal & energy | `Q [kW] = ṁ × h_fg / 3600` · `E [GJ/yr] = ṁ × h_fg × hours / 10⁶` | `thermal_loss_kw`, `energy_loss_gj_per_year` |
| 4 · Fuel waste | `V_fuel [m³/yr] = E × 1000 / (η_boiler × LHV [MJ/m³])` | `fuel_waste_m3_per_year` |
| 5 · Annual cost | `Annual cost = V_fuel × fuel price per m³` | `annual_cost` |

The Web UI's *Calculation basis* box and the Excel report's *Summary & Basis* sheet print these same equations with your substituted numbers.

### Engineering basis

**Napier's choked-flow orifice equation for saturated steam.** In its
published imperial form:

```
W [lb/h] = 51.43 × A [in²] × P [psia]        (ideal nozzle flow, Cd = 1)
```

Converted to SI (`1 lb = 0.45359237 kg`, `1 in² = 645.16 mm²`,
`1 bar = 14.5037738 psi`):

```
ṁ [kg/h] = 0.52444 × Cd × A [mm²] × P_abs [bar]
A = π × d² / 4        (equivalent circular leak orifice, diameter d in mm)
P_abs = pressure_barg + 1.01325 bar
```

**Saturated-steam latent heat (`h_fg`).** Interpolated linearly from an
embedded, documented table of IAPWS-95 saturation values at 0–25 bar(g)
(2256.5 kJ/kg at 0 bar(g) down to 1830.5 kJ/kg at 25 bar(g)) — no guessed
magic formulas. The latent heat at the line pressure is the boiler heat that
must be supplied again to replace each kilogram of lost steam.

**Assumptions & limits**

- Dry saturated steam; superheated steam is less dense and leaks slightly less.
- **Choked flow** — valid while the downstream absolute pressure is below
  about 58 % of the upstream absolute pressure (true when discharging to
  atmosphere; check high-back-pressure condensate return systems). Below
  roughly 1 bar(g) the flow may no longer be choked and the formula overstates it.
- A **fully failed-open** trap passing its full seat/orifice area. A partly
  leaking trap passes a fraction of this.
- Defaults (`Cd = 0.70`, `8000 h/yr`, `η = 0.80`, natural gas LHV `36.0 MJ/m³`)
  are **illustrative screening values** — replace them with your trap data
  sheet, measured operating hours, boiler efficiency and local fuel price.
- The result is a **screening estimate for energy audits and maintenance
  prioritisation, not a measurement or a design calculation.** Verify orifice
  size and discharge coefficient against the trap manufacturer's data.

### Install / run

No installation is required — just Python 3.9+ (the optional Excel features need `openpyxl`):

```bash
git clone https://github.com/babakhadidi/steam-trap-loss-calc.git
cd steam-trap-loss-calc

# Single trap
python3 steam_trap_loss.py --pressure 7 --orifice 3 --price 1500 --currency IRT

# Several identical traps, JSON output
python3 steam_trap_loss.py --pressure 10 --orifice 4 --count 2 --json

# Batch trap audit from CSV
python3 steam_trap_loss.py --csv examples/sample_audit.csv --price 1500

# ... or from an Excel workbook (needs the optional openpyxl package)
pip install openpyxl          # or: pip install -e ".[excel]"
python3 steam_trap_loss.py --excel examples/sample_audit.xlsx --price 1500

# Also write the branded Excel report (.xlsx) — single trap or batch
python3 steam_trap_loss.py --pressure 7 --orifice 3 --price 1500 --out-excel report.xlsx
python3 steam_trap_loss.py --csv examples/sample_audit.csv --price 1500 --out-excel report.xlsx

# Run the tests
python3 -m unittest discover -s tests -v
```

Optional editable install (adds the `steam-trap-loss` command, with the `excel` extra for Excel I/O):

```bash
pip install -e ".[excel]"
steam-trap-loss --pressure 7 --orifice 3
```

### Standalone Windows executable (`.exe`) — no Python needed

Every release ships a single-file **`steam-trap-loss-calc.exe`** built with PyInstaller on
GitHub Actions (`windows-latest`, Python 3.12), with `openpyxl` bundled so Excel `.xlsx`
input and `--out-excel` reports work out of the box — nothing to install on Windows.

- **Download:** [Releases](https://github.com/babakhadidi/steam-trap-loss-calc/releases) — the `.exe` is attached to each version tag (`v*`), together with `web/index.html`.
- **Latest build from `main`:** the **Actions** tab → *Build Windows EXE* → the newest run → artifact **`steam-trap-loss-calc-windows-exe`**.

```powershell
.\steam-trap-loss-calc.exe --version
.\steam-trap-loss-calc.exe --pressure 7 --orifice 3 --price 1500 --currency IRT
.\steam-trap-loss-calc.exe --pressure 7 --orifice 3 --price 1500 --out-excel report.xlsx
```

Every build runs the full unit-test suite and smoke-tests the `.exe` (`--version` and a
single-trap run that writes an `.xlsx` report) before uploading it.

### Excel input & output (`.xlsx`)

Excel support is optional and loaded lazily — the core calculator stays standard-library only.

**Input — `--excel PATH`** (or simply pass a `.xlsx` path to `--csv`, which auto-detects it):

- Reads the **first worksheet**. Row 1 holds the column names — the same names and aliases as the batch CSV (`pressure_barg`, `orifice_mm` required; `tag`, `location`, `notes`, `discharge_coeff`, `trap_count`, `operating_hours_per_year`, `boiler_efficiency`, `fuel_lhv_mj_per_m3`, `fuel_price_per_m3`, `currency` optional). Every following non-empty row is one trap row.
- `examples/sample_audit.xlsx` is the ready-made Excel twin of `examples/sample_audit.csv` (illustrative / hypothetical data only).
- Legacy `.xls` binary workbooks are not supported — save as `.xlsx` or `.csv` (a clear message tells you so).

**Output — `--out-excel PATH`** (works in single-trap mode, CSV mode and Excel-input mode):

| Sheet | Contents |
|---|---|
| **`Loss Breakdown`** | Brand banner `BH | Babak Hadidi — EnergyPilot AI | babakhadidi.ir`, a dark-teal (`#0B3238`) header row with gold labels, one row per trap — `Tag`, `Location`, `Pressure bar(g)`, `Orifice mm`, `Cd`, `Count`, `Hours/yr`, `h_fg kJ/kg`, `Steam kg/h`, `Steam ton/yr`, `Thermal kW`, `Energy GJ/yr`, `Fuel Waste m3/yr`, `Annual Cost` — alternating warm-cream rows (`#F6F2EA`), and a bold **TOTAL** row with **live Excel `SUM(...)` formulas** (e.g. `=SUM(I6:I10)`). |
| **`Summary & Basis`** | Total facility losses, the exact equations (SI Napier `0.52444`, IAPWS-95 `h_fg`, `η_boiler`, `LHV`), the screening assumptions & limits, the disclaimer, and verified links to `babakhadidi.ir`. |

```bash
python3 steam_trap_loss.py --csv examples/sample_audit.csv --price 1500 --out-excel report.xlsx
# -> Excel report written: report.xlsx  (sheets: 'Loss Breakdown' with SUM totals, 'Summary & Basis')
```

If `openpyxl` is not installed, any Excel feature stops with a clear message (installing it with `pip install openpyxl`, or saving the workbook as CSV) and exit code `2`. `--json` output stays pure JSON even when a workbook is also written. In the browser, the Web UI's **Export Excel (.xls)** button produces the same loss-breakdown workbook with no dependencies at all.

### Python API

```python
from steam_trap_loss import calculate_trap_loss

result = calculate_trap_loss(
    pressure_barg=7.0,          # bar gauge (0..25)
    orifice_mm=3.0,             # equivalent leak orifice diameter, mm
    discharge_coeff=0.70,       # default screening value
    operating_hours_per_year=8000,
    boiler_efficiency=0.80,
    fuel_lhv_mj_per_m3=36.0,    # natural gas
    fuel_price_per_m3=1500.0,   # optional
    currency="IRT",             # label only; e.g. "IRT", "USD", "EUR"
    trap_count=1,
)

print(result.steam_loss_kg_per_h, result.annual_cost)
print(result.to_dict())
```

Batch API:

```python
from steam_trap_loss import load_batch_csv, summarize_batch

items = load_batch_csv("examples/sample_audit.csv",
                       defaults={"fuel_price_per_m3": 1500.0, "currency": "IRT"})
totals = summarize_batch(items)
print(totals["steam_loss_ton_per_year"], totals["annual_cost"])
```

Excel API (needs the optional `openpyxl` package):

```python
from steam_trap_loss import load_batch_excel, export_excel_report

items = load_batch_excel("examples/sample_audit.xlsx",
                         defaults={"fuel_price_per_m3": 1500.0, "currency": "IRT"})
export_excel_report(items, "report.xlsx")   # -> sheets: Loss Breakdown, Summary & Basis
```

### CLI options

| Option | Default | Meaning |
|---|---|---|
| `--pressure` | required | Upstream steam pressure, bar gauge (0–25) |
| `--orifice` | required | Equivalent leak orifice diameter, mm (> 0) |
| `--cd` | `0.70` | Discharge coefficient, `0 < Cd ≤ 1` |
| `--hours` | `8000` | Operating hours per year (`0 < h ≤ 8760`) |
| `--eff` | `0.80` | Boiler efficiency (`0 < η ≤ 1`) |
| `--lhv` | `36.0` | Fuel LHV, MJ/m³ |
| `--price` | none | Fuel price per m³ (enables `annual_cost`) |
| `--currency` | `IRT` | Currency label for the cost |
| `--count` | `1` | Number of identical traps |
| `--csv PATH` | none | Batch audit file: CSV — or an `.xlsx`/`.xlsm` workbook, auto-detected (e.g. `examples/sample_audit.csv`) |
| `--excel PATH` | none | Batch audit Excel workbook (`.xlsx`/`.xlsm`; first sheet, header row in row 1; needs `openpyxl`) |
| `--out-excel PATH` | none | Also write the branded Excel report (`.xlsx`: `Loss Breakdown` with `SUM` totals + `Summary & Basis`; needs `openpyxl`) |
| `--json` | off | Machine-readable JSON output (never mixed with the banner) |

Batch columns: required `pressure_barg`, `orifice_mm`; optional `tag`,
`location`, `notes`, `discharge_coeff`, `trap_count`,
`operating_hours_per_year`, `boiler_efficiency`, `fuel_lhv_mj_per_m3`,
`fuel_price_per_m3`, `currency`. Per-row values override CLI defaults. The
same columns apply to row 1 of the first sheet of an `.xlsx` workbook.
`examples/sample_audit.csv` and `examples/sample_audit.xlsx` are
**illustrative / hypothetical** data only.

### Example output (illustrative)

```
$ python3 steam_trap_loss.py --pressure 7 --orifice 3 --price 1500 --currency IRT
════════════════════════════════════════════════════════════════════
  ◈ BH  ·  EnergyPilot AI  ·  Industrial Steam Audit
  Steam Trap Loss Calculator  v0.2.0  ·  babakhadidi.ir
──────────────────────────────────────────────────────────────────────
  ṁ steam flow [kg/h]   η boiler efficiency   Q thermal loss [kW]
  h_fg latent heat [kJ/kg]   Δ loss   Cd discharge coefficient
════════════════════════════════════════════════════════════════════

Steam Trap Loss Estimate (screening calculation - illustrative defaults)
====================================================================
Pressure              : 7.00 bar(g)  (8.0132 bar absolute)
Leak orifice diameter : 3.00 mm  (7.069 mm2)
Discharge coefficient : 0.70
Traps (identical)     : 1
Operating hours       : 8,000 h/yr
Boiler efficiency     : 80.0 %
Fuel LHV              : 36.00 MJ/m3
Latent heat h_fg      : 2047.2 kJ/kg
--------------------------------------------------------------------
Steam loss            : 20.79 kg/h
Annual steam loss     : 166.4 ton/yr
Thermal loss          : 11.82 kW
Annual energy loss    : 340.6 GJ/yr
Fuel waste            : 11,825 m3/yr
Annual cost           : 17,737,157 IRT/yr  (at 1,500 IRT/m3)
```

(The price of 1,500 IRT/m³ and all example values are illustrative only. `--json` prints only the machine-readable JSON, with no banner.)

### Links

- Website: <https://babakhadidi.ir/>
- Energy tools page: <https://babakhadidi.ir/%D8%A7%D8%A8%D8%B2%D8%A7%D8%B1%D9%87%D8%A7%DB%8C-%D8%A7%D9%86%D8%B1%DA%98%DB%8C/>
- Article — *تله بخار خراب چطور خودش را نشان می‌دهد؟*: <https://babakhadidi.ir/%d8%aa%d9%84%d9%87-%d8%a8%d8%ae%d8%a7%d8%b1-%d8%ae%d8%b1%d8%a7%d8%a8/>
- Course — *دوره جامع تله‌های بخار (Steam Traps)*: <https://babakhadidi.ir/%d8%af%d9%88%d8%b1%d9%87-%d8%ac%d8%a7%d9%85%d8%b9-%d8%aa%d9%84%d9%87%d9%87%d8%a7%db%8c-%d8%a8%d8%ae%d8%a7%d8%b1-steam-traps/>

### Roadmap

This repository is the first module of the **EnergyPilot AI Open-Source
Toolkit** (`energypilot-toolkit`) — a set of zero-dependency energy
engineering calculators for energy audits, ISO 50001 energy reviews and
measurement & verification (M&V) work. Planned modules include boiler
efficiency, steam loss, compressed-air leaks, pumps and fans, and baseline
/ EnPI helpers.

### Disclaimer

This software is provided "as is", without warranty of any kind. The
calculations are engineering screening estimates based on the stated
assumptions and illustrative defaults; they are not a substitute for field
measurement, manufacturer data or the judgement of a qualified engineer.

### License

MIT © 2027 Babak Hadidi — see [LICENSE](LICENSE).

---

## فارسی

### این ابزار چه محاسبه می‌کند؟

تله بخار خراب (باز مانده) یک نشتی پیوسته و پنهان در بخار و سوخت کارخانه است.
این ابزار تنها با دو عدد که برای هر تله موجود است — فشار خط و قطر دهانهٔ
تله (اوریفیس) — خروجی‌های زیر را برای یک تله یا برای کل ممیزی تله‌ها از روی
یک فایل CSV یا اکسل محاسبه می‌کند:

| خروجی | واحد | توضیح |
|---|---|---|
| `steam_loss_kg_per_h` | kg/h | دبی بخار عبوری از دهانهٔ نشتی (جریان خفه‌شده) |
| `steam_loss_ton_per_year` | تن/سال | `kg/h × ساعت کارکرد / 1000` |
| `thermal_loss_kw` | kW | `اتلاف بخار × h_fg / 3600` |
| `energy_loss_gj_per_year` | GJ/سال | `اتلاف بخار × h_fg × ساعت / 10⁶` |
| `fuel_waste_m3_per_year` | m³/سال | `اتلاف انرژی / (راندمان دیگ × ارزش حرارتی سوخت)` |
| `annual_cost` | واحد پول/سال | فقط وقتی قیمت سوخت (`fuel_price_per_m3`) داده شود |

همهٔ خروجی‌های اتلاف، مجموع برای `trap_count` تلهٔ یکسان هستند (پیش‌فرض `1`).

### رابط وب تعاملی (`web/index.html`) — بدون ساخت، یک فایل

فایل **[`web/index.html`](web/index.html)** را مستقیم در هر مرورگری باز کنید (دوبار کلیک، کشیدن روی تب، یا میزبانی روی هر سرور استاتیک). نه نصبی، نه مرحلهٔ ساخت، نه تصویر/فونت/کتابخانهٔ بیرونی — همه‌چیز HTML، CSS، JS و SVG درون همان یک فایل است.

![ماشین‌حساب اتلاف تله بخار — رابط وب تعاملی](docs/web-ui.png)

| چه چیزی می‌گیرید | جزئیات |
|---|---|
| **شماتیک زندهٔ SVG تلهٔ بخار** | گیج فشار عقربه‌ای که عقربه‌اش با `pressure_barg` می‌چرخد (۰ تا ۲۵ بار گیج)، بدنهٔ برش‌خوردهٔ تله که دهانهٔ نشتی‌اش با `orifice_mm` باز و بسته می‌شود، و فوارهٔ درخشان بخار خروجی به هدر برگشت کندانس که شدتش با اتلاف محاسبه‌شدهٔ `kg/h` تغییر می‌کند — با برچسب‌های `P₁`، `ṁ [kg/h]`، `h_fg [kJ/kg]`، `η_boiler` و `Q [kW]`. |
| **نوار ۴ شاخص کلیدی** | اتلاف بخار (kg/h و t/yr) · اتلاف حرارتی (kW و GJ/yr) · هدر رفت سوخت (m³/yr) · هزینهٔ سالانه (واحد پول/yr). |
| **نمودار حساسیت به قطر دهانه** | نمودار میله‌ای زندهٔ SVG برای مقایسهٔ دهانه‌های **۳ / ۵ / ۸ میلی‌متر** — اتلاف بخار و هزینهٔ سالانه با فشار، راندمان، قیمت و واحد پول فعلی شما؛ گزینهٔ انتخاب‌شده با کادر طلایی مشخص است. |
| **مبنای محاسبه** | جعبهٔ بازشو/بستنی که اعداد جای‌گذاری‌شدهٔ دقیق معادله‌های ۱، ۲ و ۳ را همراه با تغییر کنترل‌ها نشان می‌دهد. |
| **حالت ممیزی دسته‌ای** | بارگذاری ممیزی نمونهٔ ۵ تله‌ای (`ST-01 … ST-05`، همان سطرهای `examples/sample_audit.csv`)، کشیدن و رها کردن فایل `.csv` خودتان، مرتب‌سازی جدول مهندسی از هر ستون، سطر جمع کل، و **Export CSV** یا **Export Excel (.xls)**. |

این صفحه **همان** جدول ۲۶ نقطه‌ای `h_fg` مبتنی بر IAPWS-95 و همان ثابت SI ناپیر را که در `steam_trap_loss.py` هست، در خود دارد؛ پس داشبورد و خط فرمان برای ورودی‌های یکسان خروجی یکسان می‌دهند.

**Export Excel (.xls) در مرورگر** یک کارپوشهٔ سازگار با اکسل از نوع SpreadsheetML و بدون هیچ وابستگی می‌سازد: سربرگ `BH | Babak Hadidi — EnergyPilot AI | babakhadidi.ir`، جدول کامل تفکیک تلفات، سطر جمع کل با فرمول زندهٔ `SUM()`، و شیت `Summary & Basis` با معادله‌ها، فرض‌ها و پیوندها. مستقیم در Microsoft Excel باز می‌شود (اکسل ممکن است یک بار برای تأیید قالب فایل سؤال کند — **Yes** را بزنید). وقتی ممیزی بارگذاری نشده باشد، هر دو دکمهٔ خروجی، محاسبهٔ تک‌تلهٔ فعلی را خروجی می‌دهند.

> فایل‌های `.xlsx` در مرورگر خوانده نمی‌شوند: شیت اول را به CSV ذخیره و بارگذاری کنید، یا از خط فرمان پایتون (`--excel` / `--out-excel`، نیازمند `openpyxl`) استفاده کنید.

پیش‌نمایش بدون نصب چیزی: `https://htmlpreview.github.io/?https://github.com/babakhadidi/steam-trap-loss-calc/blob/main/web/index.html`. برای انتشار به‌صورت سایت، پوشهٔ `web/` را روی هر میزبان استاتیک یا GitHub Pages قرار دهید (در روش شاخه‌ای، فایل را در `docs/index.html` بگذارید و *Settings → Pages → main / `/docs`* را انتخاب کنید).

### مبنای محاسبه در یک نگاه

| گام | معادله | خروجی |
|---|---|---|
| ۱ · اتلاف بخار | `ṁ [kg/h] = 0.52444 × Cd × A [mm²] × P_abs [bar]`، `A = π × d² / 4`، `P_abs = P_barg + 1.01325` | `steam_loss_kg_per_h`، `steam_loss_ton_per_year` |
| ۲ · گرمای نهان | `h_fg [kJ/kg]` از جدول توکار بخار اشباع IAPWS-95 (۰ تا ۲۵ بار گیج) با درون‌یابی خطی | `latent_heat_kj_per_kg` |
| ۳ · حرارتی و انرژی | `Q [kW] = ṁ × h_fg / 3600` · `E [GJ/yr] = ṁ × h_fg × hours / 10⁶` | `thermal_loss_kw`، `energy_loss_gj_per_year` |
| ۴ · هدر رفت سوخت | `V_fuel [m³/yr] = E × 1000 / (η_boiler × LHV [MJ/m³])` | `fuel_waste_m3_per_year` |
| ۵ · هزینهٔ سالانه | `Annual cost = V_fuel × fuel price per m³` | `annual_cost` |

### مبنای مهندسی

**معادلهٔ ناپیر (Napier) برای جریان خفه‌شدهٔ بخار اشباع از یک اوریفیس.** شکل
امپراتوری منتشرشدهٔ آن:

```
W [lb/h] = 51.43 × A [in²] × P [psia]        (جریان ایده‌آل نازل، Cd = 1)
```

معادل SI (`1 lb = 0.45359237 kg`، `1 in² = 645.16 mm²`،
`1 bar = 14.5037738 psi`):

```
ṁ [kg/h] = 0.52444 × Cd × A [mm²] × P_abs [bar]
A = π × d² / 4        (سطح مقطع اوریفیس دایره‌ای معادل، قطر d بر حسب میلی‌متر)
P_abs = pressure_barg + 1.01325 bar
```

**گرمای نهان تبخیر بخار اشباع (`h_fg`).** با درون‌یابی خطی از یک جدول مستند
و توکار مقادیر اشباع IAPWS-95 برای بازهٔ ۰ تا ۲۵ بار گیج (از ۲۲۵۶٫۵ kJ/kg در
۰ بار گیج تا ۱۸۳۰٫۵ kJ/kg در ۲۵ بار گیج) — بدون هیچ فرمول حدسی. گرمای نهان در
فشار خط همان حرارتی است که دیگ باید دوباره برای جبران هر کیلوگرم بخار تلف‌شده
تأمین کند.

**فرض‌ها و محدودیت‌ها**

- بخار اشباع خشک؛ بخار فوق‌گرم چگالی کمتری دارد و نشتی کمی کمتر است.
- **جریان خفه‌شده** — تا وقتی فشار مطلق پایین‌دست کمتر از حدود ۵۸٪ فشار مطلق
  بالادست باشد معتبر است (در تخلیه به اتمسفر همیشه برقرار است؛ در سیستم‌های
  برگشت کندانس با فشار پشت بالا باید بررسی شود). زیر حدود ۱ بار گیج ممکن است
  جریان دیگر خفه نباشد و فرمول بیش‌برآورد کند.
- تلهٔ **کاملاً باز مانده** که تمام سطح دهانهٔ خود را عبور می‌دهد؛ تلهٔ نیمه‌خراب
  کسری از این مقدار را عبور می‌دهد.
- پیش‌فرض‌ها (`Cd = 0.70`، `8000` ساعت در سال، راندمان `0.80`، ارزش حرارتی
  گاز طبیعی `36.0 MJ/m³`) **مقادیر نمونهٔ غربالگری** هستند — آن‌ها را با
  دیتاشیت تله، ساعت کارکرد واقعی، راندمان دیگ و قیمت سوخت محل جایگزین کنید.
- نتیجه یک **تخمین غربالگری برای ممیزی انرژی و اولویت‌بندی تعمیر و نگهداری
  است، نه اندازه‌گیری یا محاسبهٔ طراحی.** اندازهٔ دهانه و ضریب تخلیه را با
  دادهٔ سازندهٔ تله تأیید کنید.

### نصب و اجرا

به هیچ نصبی نیاز نیست — فقط Python 3.9 یا بالاتر (قابلیت‌های اختیاری اکسل به `openpyxl` نیاز دارند):

```bash
git clone https://github.com/babakhadidi/steam-trap-loss-calc.git
cd steam-trap-loss-calc

# یک تله
python3 steam_trap_loss.py --pressure 7 --orifice 3 --price 1500 --currency IRT

# چند تلهٔ یکسان، خروجی JSON
python3 steam_trap_loss.py --pressure 10 --orifice 4 --count 2 --json

# ممیزی دسته‌ای از فایل CSV
python3 steam_trap_loss.py --csv examples/sample_audit.csv --price 1500

# ... یا از یک کارپوشهٔ اکسل (نیازمند بستهٔ اختیاری openpyxl)
pip install openpyxl          # یا: pip install -e ".[excel]"
python3 steam_trap_loss.py --excel examples/sample_audit.xlsx --price 1500

# ساخت گزارش اکسل برندشده (.xlsx) — تک‌تله یا دسته‌ای
python3 steam_trap_loss.py --pressure 7 --orifice 3 --price 1500 --out-excel report.xlsx
python3 steam_trap_loss.py --csv examples/sample_audit.csv --price 1500 --out-excel report.xlsx

# اجرای تست‌ها
python3 -m unittest discover -s tests -v
```

نصب اختیاری editable (دستور `steam-trap-loss` را اضافه می‌کند، با افزونهٔ `excel` برای ورودی/خروجی اکسل):

```bash
pip install -e ".[excel]"
steam-trap-loss --pressure 7 --orifice 3
```

### فایل اجرایی مستقل ویندوز (`.exe`) — بدون نیاز به پایتون

هر نسخه (Release) یک فایل تک‌تکهٔ **`steam-trap-loss-calc.exe`** دارد که با PyInstaller روی
GitHub Actions (`windows-latest`، Python 3.12) ساخته می‌شود و `openpyxl` در آن بسته شده است؛
پس ورودی اکسل `.xlsx` و گزارش `--out-excel` بدون هیچ نصبی روی ویندوز کار می‌کنند.

- **دریافت:** [Releases](https://github.com/babakhadidi/steam-trap-loss-calc/releases) — فایل `.exe` به هر تگ نسخه (`v*`) همراه `web/index.html` پیوست می‌شود.
- **آخرین بیلد `main`:** زبانهٔ **Actions** ← *Build Windows EXE* ← جدیدترین اجرا ← آرتیفکت **`steam-trap-loss-calc-windows-exe`**.

```powershell
.\steam-trap-loss-calc.exe --version
.\steam-trap-loss-calc.exe --pressure 7 --orifice 3 --price 1500 --currency IRT
.\steam-trap-loss-calc.exe --pressure 7 --orifice 3 --price 1500 --out-excel report.xlsx
```

هر بیلد پیش از بارگذاری، همهٔ تست‌های واحد را اجرا می‌کند و خود `.exe` را هم دودآزمایی می‌کند
(`--version` و یک اجرای تک‌تله که گزارش `.xlsx` می‌نویسد).

### ورودی و خروجی اکسل (`.xlsx`)

پشتیبانی اکسل اختیاری است و تنبل (lazy) بارگذاری می‌شود — هستهٔ ماشین‌حساب همچنان فقط از کتابخانهٔ استاندارد پایتون است.

**ورودی — `--excel PATH`** (یا فقط مسیر یک فایل `.xlsx` را به `--csv` بدهید تا خودکار تشخیص داده شود):

- **شیت اول** خوانده می‌شود. سطر ۱ نام ستون‌ها را دارد — همان نام‌ها و نام‌های مستعار CSV دسته‌ای (`pressure_barg` و `orifice_mm` الزامی؛ `tag`، `location`، `notes`، `discharge_coeff`، `trap_count`، `operating_hours_per_year`، `boiler_efficiency`، `fuel_lhv_mj_per_m3`، `fuel_price_per_m3` و `currency` اختیاری). هر سطر غیرخالی بعدی یک تله است.
- فایل `examples/sample_audit.xlsx` نسخهٔ آمادهٔ اکسل همان `examples/sample_audit.csv` است (دادهٔ **صرفاً نمونه و فرضی**).
- کارپوشه‌های قدیمی `.xls` پشتیبانی نمی‌شوند — فایل را `.xlsx` یا `.csv` ذخیره کنید (پیام روشن راهنمایی می‌کند).

**خروجی — `--out-excel PATH`** (در حالت تک‌تله، حالت CSV و حالت ورودی اکسل کار می‌کند):

| شیت | محتوا |
|---|---|
| **`Loss Breakdown`** | سربرگ برند `BH | Babak Hadidi — EnergyPilot AI | babakhadidi.ir`، سطر عنوان به رنگ سبز تیره (`#0B3238`) با برچسب‌های طلایی، یک سطر برای هر تله — `Tag`، `Location`، `Pressure bar(g)`، `Orifice mm`، `Cd`، `Count`، `Hours/yr`، `h_fg kJ/kg`، `Steam kg/h`، `Steam ton/yr`، `Thermal kW`، `Energy GJ/yr`، `Fuel Waste m3/yr`، `Annual Cost` — سطرهای یک‌درمیان کرم گرم (`#F6F2EA`) و سطر **TOTAL** پررنگ با **فرمول‌های زندهٔ `SUM(...)` اکسل** (مثل `=SUM(I6:I10)`). |
| **`Summary & Basis`** | مجموع تلفات کارخانه، معادله‌های دقیق (ناپیر SI با `0.52444`، جدول `h_fg` مبتنی بر IAPWS-95، `η_boiler`، `LHV`)، فرض‌ها و محدودیت‌های غربالگری، سلب مسئولیت و پیوندهای تأییدشده به `babakhadidi.ir`. |

```bash
python3 steam_trap_loss.py --csv examples/sample_audit.csv --price 1500 --out-excel report.xlsx
# -> Excel report written: report.xlsx  (sheets: 'Loss Breakdown' with SUM totals, 'Summary & Basis')
```

اگر `openpyxl` نصب نباشد، هر قابلیت اکسل با پیام روشن متوقف می‌شود (نصب با `pip install openpyxl` یا ذخیرهٔ کارپوشه به‌صورت CSV) و کد خروج `2` برمی‌گردد. خروجی `--json` حتی وقتی کارپوشه هم نوشته می‌شود، JSON خالص می‌ماند. در مرورگر، دکمهٔ **Export Excel (.xls)** رابط وب همین کارپوشهٔ تفکیک تلفات را بدون هیچ وابستگی می‌سازد.

### API پایتون

```python
from steam_trap_loss import calculate_trap_loss

result = calculate_trap_loss(
    pressure_barg=7.0,          # بار گیج (0..25)
    orifice_mm=3.0,             # قطر اوریفیس نشتی معادل، میلی‌متر
    discharge_coeff=0.70,       # مقدار پیش‌فرض غربالگری
    operating_hours_per_year=8000,
    boiler_efficiency=0.80,
    fuel_lhv_mj_per_m3=36.0,    # گاز طبیعی
    fuel_price_per_m3=1500.0,   # اختیاری
    currency="IRT",             # فقط برچسب؛ مثلاً "IRT"، "USD"، "EUR"
    trap_count=1,
)

print(result.steam_loss_kg_per_h, result.thermal_loss_kw)
print(result.to_dict())
```

API اکسل (نیازمند بستهٔ اختیاری `openpyxl`):

```python
from steam_trap_loss import load_batch_excel, export_excel_report

items = load_batch_excel("examples/sample_audit.xlsx",
                         defaults={"fuel_price_per_m3": 1500.0, "currency": "IRT"})
export_excel_report(items, "report.xlsx")   # -> شیت‌ها: Loss Breakdown، Summary & Basis
```

### گزینه‌های خط فرمان

| گزینه | پیش‌فرض | معنی |
|---|---|---|
| `--pressure` | الزامی | فشار بخار بالادست، بار گیج (۰ تا ۲۵) |
| `--orifice` | الزامی | قطر اوریفیس نشتی معادل، میلی‌متر (> ۰) |
| `--cd` | `0.70` | ضریب تخلیه، `0 < Cd ≤ 1` |
| `--hours` | `8000` | ساعت کارکرد در سال (`0 < h ≤ 8760`) |
| `--eff` | `0.80` | راندمان دیگ (`0 < η ≤ 1`) |
| `--lhv` | `36.0` | ارزش حرارتی پایین سوخت، MJ/m³ |
| `--price` | ندارد | قیمت سوخت در مترمکعب (فعال‌کنندهٔ `annual_cost`) |
| `--currency` | `IRT` | برچسب واحد پول هزینه |
| `--count` | `1` | تعداد تله‌های یکسان |
| `--csv PATH` | ندارد | فایل ممیزی دسته‌ای: CSV — یا کارپوشهٔ `.xlsx`/`.xlsm` که خودکار تشخیص داده می‌شود |
| `--excel PATH` | ندارد | کارپوشهٔ اکسل ممیزی دسته‌ای (`.xlsx`/`.xlsm`؛ شیت اول، سطر عنوان در سطر ۱؛ نیازمند `openpyxl`) |
| `--out-excel PATH` | ندارد | ساخت گزارش اکسل برندشده (`.xlsx`: شیت `Loss Breakdown` با جمع‌های `SUM` + شیت `Summary & Basis`؛ نیازمند `openpyxl`) |
| `--json` | خاموش | خروجی JSON (هرگز با سربرگ برند مخلوط نمی‌شود) |

ستون‌های دسته‌ای: `pressure_barg` و `orifice_mm` الزامی؛ `tag`،
`location`، `notes`، `discharge_coeff`، `trap_count`،
`operating_hours_per_year`، `boiler_efficiency`، `fuel_lhv_mj_per_m3`،
`fuel_price_per_m3` و `currency` اختیاری. مقدار هر سطر بر پیش‌فرض خط فرمان
اولویت دارد. همین ستون‌ها در سطر ۱ شیت اول یک کارپوشهٔ `.xlsx` هم معتبرند.
دادهٔ `examples/sample_audit.csv` و `examples/sample_audit.xlsx` **صرفاً نمونه و فرضی** است.

### نمونهٔ خروجی (فرضی)

```
$ python3 steam_trap_loss.py --pressure 7 --orifice 3 --price 1500 --currency IRT
════════════════════════════════════════════════════════════════════
  ◈ BH  ·  EnergyPilot AI  ·  Industrial Steam Audit
  Steam Trap Loss Calculator  v0.2.0  ·  babakhadidi.ir
──────────────────────────────────────────────────────────────────────
  ṁ steam flow [kg/h]   η boiler efficiency   Q thermal loss [kW]
  h_fg latent heat [kJ/kg]   Δ loss   Cd discharge coefficient
════════════════════════════════════════════════════════════════════

Steam Trap Loss Estimate (screening calculation - illustrative defaults)
====================================================================
Pressure              : 7.00 bar(g)  (8.0132 bar absolute)
Leak orifice diameter : 3.00 mm  (7.069 mm2)
Discharge coefficient : 0.70
Traps (identical)     : 1
Operating hours       : 8,000 h/yr
Boiler efficiency     : 80.0 %
Fuel LHV              : 36.00 MJ/m3
Latent heat h_fg      : 2047.2 kJ/kg
--------------------------------------------------------------------
Steam loss            : 20.79 kg/h
Annual steam loss     : 166.4 ton/yr
Thermal loss          : 11.82 kW
Annual energy loss    : 340.6 GJ/yr
Fuel waste            : 11,825 m3/yr
Annual cost           : 17,737,157 IRT/yr  (at 1,500 IRT/m3)
```

(قیمت ۱۵۰۰ IRT بر مترمکعب و همهٔ اعداد مثال، صرفاً فرضی و نمونه هستند. `--json` فقط JSON خالص را چاپ می‌کند و سربرگ برند ندارد.)

### پیوندها

- وب‌سایت: <https://babakhadidi.ir/>
- صفحهٔ ابزارهای انرژی: <https://babakhadidi.ir/%D8%A7%D8%A8%D8%B2%D8%A7%D8%B1%D9%87%D8%A7%DB%8C-%D8%A7%D9%86%D8%B1%DA%98%DB%8C/>
- مقالهٔ «تله بخار خراب چطور خودش را نشان می‌دهد؟»: <https://babakhadidi.ir/%d8%aa%d9%84%d9%87-%d8%a8%d8%ae%d8%a7%d8%b1-%d8%ae%d8%b1%d8%a7%d8%a8/>
- دورهٔ جامع تله‌های بخار (Steam Traps): <https://babakhadidi.ir/%d8%af%d9%88%d8%b1%d9%87-%d8%ac%d8%a7%d9%85%d8%b9-%d8%aa%d9%84%d9%87%d9%87%d8%a7%db%8c-%d8%a8%d8%ae%d8%a7%d8%b1-steam-traps/>

### نقشهٔ راه

این مخزن اولین ماژول **جعبه‌ابزار متن‌باز EnergyPilot AI** (`energypilot-toolkit`)
است: مجموعه‌ای از ماشین‌حساب‌های انرژی بدون وابستگی برای ممیزی انرژی، بازنگری
انرژی ISO 50001 و راستی‌آزمایی صرفه‌جویی (M&V). ماژول‌های بعدی شامل راندمان
بویلر، اتلاف بخار، نشتی هوای فشرده، پمپ‌ها و فن‌ها و ابزارهای خط مبنا و EnPI است.

### سلب مسئولیت

این نرم‌افزار «همان‌طور که هست» و بدون هیچ ضمانتی ارائه می‌شود. محاسبات،
تخمین‌های غربالگری مهندسی بر پایهٔ فرض‌ها و پیش‌فرض‌های نمونهٔ ذکرشده هستند و
جای اندازه‌گیری میدانی، دادهٔ سازنده یا قضاوت مهندس واجد صلاحیت را نمی‌گیرند.

### مجوز

MIT © 2027 Babak Hadidi — فایل [LICENSE](LICENSE).
