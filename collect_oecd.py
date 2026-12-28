"""
collect_oecd.py  -  Converts OECD Family Database Excel files into tidy CSVs

Each file is detected automatically from its sheet names and saved as a tidy
CSV with the columns: country, iso3, year, value.

Supported files (OECD Family Database)
  SF2.3  Age of mothers at childbirth (sheet "Mean-age-first-birth")
         -> data/mean_age_first_birth.csv
         PDF: https://webfs.oecd.org/Els-com/Family_Database/SF_2_3_Age_mothers_childbirth.pdf
  SF2.4  Share of births outside of marriage (sheet "Births_outside_marriage")
         -> data/share_births_outside_marriage.csv
         PDF:   https://webfs.oecd.org/Els-com/Family_Database/SF_2_4_Share_births_outside_marriage.pdf
         Excel: https://webfs.oecd.org/Els-com/Family_Database/SF_2_4_Share_births_outside_marriage.xlsx
  The Excel link of each indicator is on the first page of its PDF.

Setup
  Download the Excel file(s) and put them in ./raw/  (or pass the paths as arguments).

Usage
  python collect_oecd.py                              # converts every .xlsx found in ./raw/
  python collect_oecd.py path/to/file1.xlsx file2.xlsx

Notes
  - ".." in the OECD sheets means "not available" and is dropped.
  - Averages such as "OECD-27" and "EU-23" are excluded: only single countries are kept.
  - Korea's first-birth series comes from KOSIS (Mean Age of Mother by Birth Order);
    for Australia, Japan, Korea and New Zealand the SF2.4 share is based on
    ex-nuptial births, while other countries use the mother's marital status
    (see the notes inside the OECD file).
"""

import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd

DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)
RAW_DIR = Path("raw")

# sheet name -> (output file name, source note)
DATASETS = {
    "Mean-age-first-birth": ("mean_age_first_birth", "OECD Family Database SF2.3 (Excel)"),
    "Births_outside_marriage": ("share_births_outside_marriage", "OECD Family Database SF2.4 (Excel)"),
}

# Country name (as written in the OECD sheets) -> ISO3 code, for joining with other data.
ISO3 = {
    "Australia": "AUS", "Austria": "AUT", "Belgium": "BEL", "Canada": "CAN", "Chile": "CHL",
    "Czechia": "CZE", "Czech Republic": "CZE", "Colombia": "COL", "Costa Rica": "CRI",
    "Denmark": "DNK", "Estonia": "EST", "Finland": "FIN", "France": "FRA", "Germany": "DEU",
    "Greece": "GRC", "Hungary": "HUN", "Iceland": "ISL", "Ireland": "IRL", "Israel": "ISR",
    "Italy": "ITA", "Japan": "JPN", "Korea": "KOR", "Latvia": "LVA", "Lithuania": "LTU",
    "Luxembourg": "LUX", "Mexico": "MEX", "Netherlands": "NLD", "New Zealand": "NZL",
    "Norway": "NOR", "Poland": "POL", "Portugal": "PRT", "Slovak Republic": "SVK",
    "Slovenia": "SVN", "Spain": "ESP", "Sweden": "SWE", "Switzerland": "CHE",
    "Türkiye": "TUR", "United Kingdom": "GBR", "United States": "USA", "Brazil": "BRA",
    "China": "CHN", "India": "IND", "Indonesia": "IDN", "Russian Federation": "RUS",
    "South Africa": "ZAF", "Bulgaria": "BGR", "Croatia": "HRV", "Cyprus": "CYP",
    "Malta": "MLT", "Romania": "ROU",
}


def parse_sheet(xlsx_path, sheet):
    raw = pd.read_excel(xlsx_path, sheet_name=sheet, header=None)

    # The header row is the one whose first cell says "Country".
    hdr_row = raw.index[raw[0] == "Country"][0]
    header = raw.iloc[hdr_row]

    # Year columns are the header cells that are whole numbers (skips e.g. a "Note" column).
    year_cols = {
        col: int(v)
        for col, v in header.items()
        if col != 0 and isinstance(v, (int, float)) and pd.notna(v) and float(v).is_integer()
    }

    wide = raw.iloc[hdr_row + 1:, [0] + list(year_cols)].copy()
    wide.columns = ["country"] + list(year_cols.values())
    wide = wide[wide["country"].isin(ISO3)]  # keeps countries, drops averages and notes

    long = wide.melt(id_vars="country", var_name="year", value_name="value")
    long["value"] = pd.to_numeric(long["value"], errors="coerce")  # ".." becomes NaN
    long = long.dropna(subset=["value"])
    long["iso3"] = long["country"].map(ISO3)
    return (
        long[["country", "iso3", "year", "value"]]
        .sort_values(["iso3", "year"])
        .reset_index(drop=True)
    )


def convert(xlsx_path):
    sheets = pd.ExcelFile(xlsx_path).sheet_names
    sheet = next((s for s in DATASETS if s in sheets), None)
    if sheet is None:
        raise RuntimeError(f"{xlsx_path}: no known sheet found. Sheets present: {sheets}")
    name, source = DATASETS[sheet]
    df = parse_sheet(xlsx_path, sheet)

    out = DATA_DIR / f"{name}.csv"
    df.to_csv(out, index=False, encoding="utf-8-sig")

    meta_path = DATA_DIR / "_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta[name] = {
        "file": out.name,
        "rows": int(len(df)),
        "source": source,
        "collected_on": date.today().isoformat(),
    }
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"saved {out} ({len(df)} rows, {df.iso3.nunique()} countries, "
          f"years {df.year.min()}-{df.year.max()})")


def main():
    paths = [Path(p) for p in sys.argv[1:]] or sorted(RAW_DIR.glob("*.xlsx"))
    if not paths:
        sys.exit("No Excel files given and none found in ./raw/. See the Setup section above.")
    for p in paths:
        if not p.exists():
            sys.exit(f"File not found: {p}")
        convert(p)


if __name__ == "__main__":
    main()
