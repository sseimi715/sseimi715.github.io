"""
build_korea_segments.py  -  Splits the years between age 18 and a Korean woman's first birth into four stages

Input  (created by collect_kosis.py, all from KOSIS / Statistics Korea):
  data/kosis_graduation_period.csv     months from entry to graduation, women aged 15-29, four-year programmes
  data/kosis_first_job_period.csv      months from graduation to the first job, women aged 15-29
  data/kosis_age_first_marriage.csv    mean age at first marriage, wives, whole country
  data/kosis_age_first_birth_mother.csv  mean age of the mother at the first birth, whole country

Output:
  data/korea_segments.csv    one row per year and stage: year, stage, order, years, y0, y1, age_birth

The four stages, in years since the assumed entry age:
  1. Study                         = months from entry to graduation / 12
  2. Job search                    = months from graduation to the first job / 12
  3. First job to first marriage   = what is left: mean age at first marriage - entry age - stage 1 - stage 2
                                     (it is NOT measured directly; it collects everything that is not measured)
  4. First marriage to first birth = mean age at first birth - mean age at first marriage

Important limits (also listed in the limitations notes of the project):
  - The entry age is an assumption (ENTRY_AGE below); re-taking the entrance exam and military service are not modelled.
  - Stages 1 and 2 describe graduates aged 15-29; the marriage and birth ages describe all women of that year.
  - The first-job time only covers graduates who have worked at least once.

Usage
  python build_korea_segments.py
"""

import json
from datetime import date
from pathlib import Path

import pandas as pd

DATA_DIR = Path("data")

# ----- choices (change here, then run the script again) -------------------------------------------
ENTRY_AGE = 18              # assumed age at entry to university
AGE_GROUP = "15~29세"       # age group of the youth survey
SEX = "여자"                # women
DEGREE = "4년제"            # four-year programmes
FIRST_JOB_ITEM = "첫 취업 평균소요기간"
REGION = "전국"             # whole country
MARRIAGE_ITEM = "아내"      # wives
BIRTH_ITEM = "첫째 아"      # first-born child
# ---------------------------------------------------------------------------------------------------

STAGES = [
    (1, "Study"),
    (2, "Job search"),
    (3, "First job to first marriage"),
    (4, "First marriage to first birth"),
]


def read(name):
    df = pd.read_csv(DATA_DIR / name)
    df["year"] = df["PRD_DE"].astype(str).str[:4].astype(int)   # "202405" (May 2024) or "2024"
    df["value"] = pd.to_numeric(df["DT"], errors="coerce")      # "-" means no data and becomes NaN
    return df


def pick(df, label, **filters):
    rows = df
    for column, wanted in filters.items():
        rows = rows[rows[column] == wanted]
    if rows.empty:
        raise SystemExit(f"No rows found for {label} with {filters}. Check the names printed by collect_kosis.py.")
    return rows.groupby("year")["value"].mean().rename(label)   # one value per year


def main():
    study = pick(read("kosis_graduation_period.csv"), "study_months", C1_NM=AGE_GROUP, C2_NM=SEX, ITM_NM=DEGREE)
    job = pick(read("kosis_first_job_period.csv"), "job_months", C1_NM=AGE_GROUP, C2_NM=SEX, ITM_NM=FIRST_JOB_ITEM)
    marriage = pick(read("kosis_age_first_marriage.csv"), "age_marriage", C1_NM=REGION, ITM_NM=MARRIAGE_ITEM)
    birth = pick(read("kosis_age_first_birth_mother.csv"), "age_birth", C1_NM=REGION, ITM_NM=BIRTH_ITEM)

    t = pd.concat([study, job, marriage, birth], axis=1).dropna().reset_index()   # years that have all four values
    t["study"] = t["study_months"] / 12
    t["job"] = t["job_months"] / 12
    t["marriage_to_birth"] = t["age_birth"] - t["age_marriage"]
    t["to_marriage"] = t["age_marriage"] - ENTRY_AGE - t["study"] - t["job"]       # the remainder

    if (t["to_marriage"] < 0).any():
        print("Warning: the remainder is negative in", list(t.loc[t["to_marriage"] < 0, "year"]))

    rows = []
    for _, r in t.iterrows():
        lengths = [r["study"], r["job"], r["to_marriage"], r["marriage_to_birth"]]
        start = 0.0
        for (order, name), length in zip(STAGES, lengths):
            rows.append({"year": int(r["year"]), "stage": name, "order": order, "years": round(length, 2),
                         "y0": round(start, 2), "y1": round(start + length, 2), "age_birth": round(r["age_birth"], 2)})
            start += length
    out = pd.DataFrame(rows).sort_values(["year", "order"])
    path = DATA_DIR / "korea_segments.csv"
    out.to_csv(path, index=False, encoding="utf-8-sig")

    meta_path = DATA_DIR / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta["korea_segments"] = {
        "file": path.name,
        "rows": int(len(out)),
        "source": f"Derived from four KOSIS tables; assumes entry at age {ENTRY_AGE}",
        "collected_on": date.today().isoformat(),
    }
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    last = int(t["year"].max())
    print(f"saved {path} ({len(out)} rows, years {int(t['year'].min())}-{last}, entry age {ENTRY_AGE})")
    r = t[t["year"] == last].iloc[0]
    total = r["age_birth"] - ENTRY_AGE
    print(f"{last}: study {r['study']:.1f} y | job search {r['job']:.1f} y | first job to marriage {r['to_marriage']:.1f} y "
          f"({r['to_marriage'] / total:.0%} of {total:.1f}) | marriage to birth {r['marriage_to_birth']:.1f} y")


if __name__ == "__main__":
    main()
