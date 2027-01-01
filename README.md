# steam-trap-loss-calc

**Steam trap leak loss, fuel waste & annual cost calculator — Python CLI + API.**
Zero external dependencies (Python 3.9+ standard library only). Open-source, MIT licensed.

Part of the upcoming **EnergyPilot AI Open-Source Toolkit** (`energypilot-toolkit`)
by [Babak Hadidi](https://babakhadidi.ir/).

A steam trap that fails open is a silent, continuous hole in a plant's steam
and fuel budget. This tool turns two numbers every trap already has — line
pressure and trap seat/orifice diameter — into steam loss (kg/h, t/yr),
thermal loss (kW, GJ/yr), fuel waste (m³/yr) and annual cost, for one trap or
an entire trap survey from a CSV file.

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

No installation is required — just Python 3.9+:

```bash
git clone https://github.com/babakhadidi/steam-trap-loss-calc.git
cd steam-trap-loss-calc

# Single trap
python3 steam_trap_loss.py --pressure 7 --orifice 3 --price 1500 --currency IRT

# Several identical traps, JSON output
python3 steam_trap_loss.py --pressure 10 --orifice 4 --count 2 --json

# Batch trap audit from CSV
python3 steam_trap_loss.py --csv examples/sample_audit.csv --price 1500

# Run the tests
python3 -m unittest discover -s tests -v
```

Optional editable install (adds the `steam-trap-loss` command):

```bash
pip install -e .
steam-trap-loss --pressure 7 --orifice 3
```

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
| `--csv PATH` | none | Batch audit CSV (e.g. `examples/sample_audit.csv`) |
| `--json` | off | Machine-readable JSON output |

Batch CSV: required columns `pressure_barg`, `orifice_mm`; optional columns
`tag`, `location`, `notes`, `discharge_coeff`, `trap_count`,
`operating_hours_per_year`, `boiler_efficiency`, `fuel_lhv_mj_per_m3`,
`fuel_price_per_m3`, `currency`. Per-row values override CLI defaults.
`examples/sample_audit.csv` is **illustrative / hypothetical** data only.

### Example output (illustrative)

```
$ python3 steam_trap_loss.py --pressure 7 --orifice 3 --price 1500 --currency IRT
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

(The price of 1,500 IRT/m³ and all example values are illustrative only.)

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
یک فایل CSV محاسبه می‌کند:

| خروجی | واحد | توضیح |
|---|---|---|
| `steam_loss_kg_per_h` | kg/h | دبی بخار عبوری از دهانهٔ نشتی (جریان خفه‌شده) |
| `steam_loss_ton_per_year` | تن/سال | `kg/h × ساعت کارکرد / 1000` |
| `thermal_loss_kw` | kW | `اتلاف بخار × h_fg / 3600` |
| `energy_loss_gj_per_year` | GJ/سال | `اتلاف بخار × h_fg × ساعت / 10⁶` |
| `fuel_waste_m3_per_year` | m³/سال | `اتلاف انرژی / (راندمان دیگ × ارزش حرارتی سوخت)` |
| `annual_cost` | واحد پول/سال | فقط وقتی قیمت سوخت (`fuel_price_per_m3`) داده شود |

همهٔ خروجی‌های اتلاف، مجموع برای `trap_count` تلهٔ یکسان هستند (پیش‌فرض `1`).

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

به هیچ نصبی نیاز نیست — فقط Python 3.9 یا بالاتر:

```bash
git clone https://github.com/babakhadidi/steam-trap-loss-calc.git
cd steam-trap-loss-calc

# یک تله
python3 steam_trap_loss.py --pressure 7 --orifice 3 --price 1500 --currency IRT

# چند تلهٔ یکسان، خروجی JSON
python3 steam_trap_loss.py --pressure 10 --orifice 4 --count 2 --json

# ممیزی دسته‌ای از فایل CSV
python3 steam_trap_loss.py --csv examples/sample_audit.csv --price 1500

# اجرای تست‌ها
python3 -m unittest discover -s tests -v
```

نصب اختیاری editable (دستور `steam-trap-loss` را اضافه می‌کند):

```bash
pip install -e .
steam-trap-loss --pressure 7 --orifice 3
```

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
| `--csv PATH` | ندارد | فایل CSV ممیزی دسته‌ای |
| `--json` | خاموش | خروجی JSON |

ستون‌های CSV دسته‌ای: `pressure_barg` و `orifice_mm` الزامی؛ `tag`،
`location`، `notes`، `discharge_coeff`، `trap_count`،
`operating_hours_per_year`، `boiler_efficiency`، `fuel_lhv_mj_per_m3`،
`fuel_price_per_m3` و `currency` اختیاری. مقدار هر سطر بر پیش‌فرض خط فرمان
اولویت دارد. دادهٔ `examples/sample_audit.csv` **صرفاً نمونه و فرضی** است.

### نمونهٔ خروجی (فرضی)

```
$ python3 steam_trap_loss.py --pressure 7 --orifice 3 --price 1500 --currency IRT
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

(قیمت ۱۵۰۰ IRT بر مترمکعب و همهٔ اعداد مثال، صرفاً فرضی و نمونه هستند.)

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
