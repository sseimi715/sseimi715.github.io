"""
build_index_tables.py  -  Tidy CSV files from three tables of the Statistics Korea "Low Fertility Statistical Indicators"
                          site (index.go.kr), and a decomposition of the change in the fertility rate

Input (download the Excel files by hand, the site has no API for them; put them in ./raw/ or pass the paths):
  1. "Age-specific share of married people" (연령별 유배우율), statistics table, 2015-2025, by sex
       https://www.index.go.kr/unity/potal/indicator/IndexInfo.do?cdNo=210&idxCd=H0005     (file name like H000502_..._excel.xlsx)
  2. "Fertility rate of married women by age" (유배우 연령별 출산율), 2000-2025
       indicator page under the same site, file name like H002701_..._excel.xlsx
  3. "Share of married people by age, by region" (시도별 연령별 유배우율), reference table 13-1 of indicator 1
       file name like 13-1__시도별_연령별_유배우율__2025_.xlsx
  The files are recognised by their first cells, so the names do not matter.

Output (data/):
  married_share_national.csv   age, sex (all, men, women), year, value in %
  married_share_sido.csv       region_kor, age, year, value in % (both sexes)
  marital_fertility.csv        age, year, value = births per 1,000 married women of that age
  marriage_decomposition.csv   period, component, value  (change in the fertility rate, births per woman)

The decomposition
  Fertility rate of married women aged 25-44 = 5 x sum over the five-year ages of  m(a) x f(a) / 1000
  with m = share of women who are married and f = births per 1,000 married women.
  A change between two years is split exactly (midpoint method) into
      marriage effect          = sum 5 x [m1 - m0] x [f0 + f1] / 2 / 1000
      marital-fertility effect = sum 5 x [f1 - f0] x [m0 + m1] / 2 / 1000
  "other" is what is left of the change in the published fertility rate (ages outside 25-44, births outside marriage,
  differences in definition). The published rate is read from data/kosis_tfr_asfr_sido.csv (whole country).

Limits
  - The census definition of "married" changes between 2020 and 2023 (sample census with de facto marriage, people
    aged 15 and over, until 2020; register-based census, people aged 18 and over, from 2023). Changes are therefore
    only split inside 2015-2020 and inside 2023-2025, never across the break.
  - The regional table counts both sexes; it is a proxy for the share of women who are married.
  - Marital fertility is published for ages 25-44 only.

Usage
  python build_index_tables.py                 # reads every .xlsx in ./raw/
  python build_index_tables.py a.xlsx b.xlsx   # or the given files
"""

import json
import sys
from datetime import date
from pathlib import Path

import openpyxl
import pandas as pd

DATA_DIR = Path("data")
RAW_DIR = Path("raw")
DATA_DIR.mkdir(exist_ok=True)

AGES = ["25~29세", "30~34세", "35~39세", "40~44세"]
PERIODS = [(2015, 2020, "2015-2020"), (2023, 2025, "2023-2025")]   # inside one census definition


def num(cell):
    """A number, or None for empty cells and for the '-' / '..' marks of the source tables."""
    try:
        return float(cell)
    except (TypeError, ValueError):
        return None


def first_cells(path):
    ws = openpyxl.load_workbook(path, data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    return ws, rows


def read_national(rows):
    """Table 1: columns are year x (all, men, women); rows are age groups."""
    years, sexes = {}, ["all", "men", "women"]
    year_row = rows[2]
    for col, v in enumerate(year_row):
        if v not in (None, ""):
            years[col] = int(v)
    out = []
    for r in rows[4:]:
        age = r[0]
        if not age or str(age).startswith(("출처", "주석")):
            break
        for col, year in years.items():
            for k, sex in enumerate(sexes):
                v = num(r[col + k]) if col + k < len(r) else None
                if v is not None:
                    out.append({"age": age, "sex": sex, "year": year, "value": v})
    return pd.DataFrame(out)


def read_marital_fertility(rows):
    years = [int(v) for v in rows[2][1:] if v not in (None, "")]
    out = []
    for r in rows[3:]:
        if not r[0] or str(r[0]).startswith(("출처", "주석")):
            break
        for year, v in zip(years, r[1:]):
            if num(v) is not None:
                out.append({"age": r[0], "year": year, "value": num(v)})
    return pd.DataFrame(out)


def read_sido(rows):
    years = [int(v) for v in rows[2][2:] if v not in (None, "")]
    out, region = [], None
    for r in rows[3:]:
        if r[0] not in (None, ""):
            region = r[0]
        if region and r[1] not in (None, ""):
            for year, v in zip(years, r[2:]):
                if num(v) is not None:
                    out.append({"region_kor": region, "age": r[1], "year": year, "value": num(v)})
    return pd.DataFrame(out)


def decompose(national, fertility):
    tfr_file = DATA_DIR / "kosis_tfr_asfr_sido.csv"
    if not tfr_file.exists():
        sys.exit(f"{tfr_file} is needed for the published fertility rate (run collect_kosis.py tfr_asfr_sido first).")
    k = pd.read_csv(tfr_file)
    k = k[(k["C1_NM"] == "전국") & (k["ITM_NM"] == "합계출산율")]
    tfr = {int(str(p)[:4]): float(v) for p, v in zip(k["PRD_DE"], k["DT"])}
    m = {(r.age, r.year): r.value / 100 for r in national[national.sex == "women"].itertuples()}
    f = {(r.age, r.year): r.value for r in fertility.itertuples()}
    rows = []
    for y0, y1, label in PERIODS:
        marriage = sum((m[(a, y1)] - m[(a, y0)]) * (f[(a, y0)] + f[(a, y1)]) / 2 * 5 / 1000 for a in AGES)
        marital = sum((f[(a, y1)] - f[(a, y0)]) * (m[(a, y0)] + m[(a, y1)]) / 2 * 5 / 1000 for a in AGES)
        total = tfr[y1] - tfr[y0]
        rows += [
            {"period": label, "component": "Share of women who are married", "value": round(marriage, 4)},
            {"period": label, "component": "Births per married woman", "value": round(marital, 4)},
            {"period": label, "component": "Other", "value": round(total - marriage - marital, 4)},
            {"period": label, "component": "Total change", "value": round(total, 4)},
        ]
    return pd.DataFrame(rows)


def main():
    paths = [Path(p) for p in sys.argv[1:]] or sorted(RAW_DIR.glob("*.xlsx"))
    if not paths:
        sys.exit("No Excel files given and none found in ./raw/ (see the top of this script).")
    national = fertility = sido = None
    for p in paths:
        ws, rows = first_cells(p)
        a1, b1 = str(rows[0][0] or ""), str(rows[0][1] or "")
        if "연령별 유배우율" in b1 and a1.startswith("통계표명"):
            national = read_national(rows)
        elif "유배우 연령별 출산율" in b1:
            fertility = read_marital_fertility(rows)
        elif "시도별 연령별 유배우율" in a1:
            sido = read_sido(rows)
        else:
            print(f"skipped {p.name}: not one of the three tables")
    if national is None or fertility is None or sido is None:
        sys.exit("Need all three tables: national married share, marital fertility, married share by region.")

    outputs = {
        "married_share_national": (national, "Statistics Korea, Low Fertility Statistical Indicators: married share by age (2015-2025)"),
        "married_share_sido": (sido, "Statistics Korea, Low Fertility Statistical Indicators: married share by age and region (both sexes)"),
        "marital_fertility": (fertility, "Statistics Korea, Low Fertility Statistical Indicators: births per 1,000 married women by age"),
        "marriage_decomposition": (decompose(national, fertility), "Derived: change in the fertility rate split into marriage share and births per married woman"),
    }
    meta_path = DATA_DIR / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    for name, (df, source) in outputs.items():
        path = DATA_DIR / f"{name}.csv"
        df.to_csv(path, index=False, encoding="utf-8-sig")
        meta[name] = {"file": path.name, "rows": int(len(df)), "source": source, "collected_on": date.today().isoformat()}
        print(f"saved {path} ({len(df)} rows)")
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(outputs["marriage_decomposition"][0].to_string(index=False))


if __name__ == "__main__":
    main()
