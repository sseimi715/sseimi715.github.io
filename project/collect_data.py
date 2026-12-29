"""
collect_data.py  -  Downloads the datasets used in this project

Fetches the project's datasets from public APIs and saves them as CSV files
in ./data/. Re-run this script to refresh everything (replication / updating).

Sources
  1. World Bank API   : fertility rate, female labour-force participation (no key)
  2. Our World in Data: female mean age at first marriage (OECD data, no key)
  3. KOSIS Open API   : Korean regional statistics (needs a key, see below)

Setup
  pip install pandas requests python-dotenv
  Create a file named .env next to this script containing:
      KOSIS_KEY=your_key_here
  Add .env to .gitignore. NEVER commit the key to GitHub.
  (In Google Colab: store the key under "Secrets" and set
   os.environ["KOSIS_KEY"] = userdata.get("KOSIS_KEY") before running.)

Usage
  python collect_data.py              # run all sources
  python collect_data.py --only wb    # run one source: wb | owid | cmr | hours_pwt | hours | kosis
"""

import argparse
import io
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # python-dotenv is optional; environment variables still work
    pass

DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)

# ----------------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------------

WB_INDICATORS = {
    "fertility_rate": "SP.DYN.TFRT.IN",    # total fertility rate
    "female_lfp": "SL.TLF.CACT.FE.ZS",     # female labour-force participation (ILO modelled)
}
WB_START, WB_END = 1990, 2025

OWID_URL = (
    "https://ourworldindata.org/grapher/age-at-marriage-women.csv"
    "?v=1&csvType=full&useColumnShortNames=false"
)

# KOSIS: generate each URL on the KOSIS Open API site
# (Open API site > Statistics data > select table > generate URL),
# choose JSON, and paste it here. The apiKey part is replaced automatically
# with KOSIS_KEY from .env, so it is fine to leave a dummy value.
# Crude marriage rate (marriages per 1,000 people), OECD Family Database SF3.1 via Our World in Data
OWID_CMR_URL = (
    "https://ourworldindata.org/grapher/marriage-rate-per-1000-inhabitants.csv"
    "?v=1&csvType=full&useColumnShortNames=false"
)

# Average annual hours worked per worker, Penn World Table via Our World in Data (long series: Korea from 1950)
OWID_HOURS_URL = (
    "https://ourworldindata.org/grapher/annual-working-hours-per-worker.csv"
    "?v=1&csvType=full&useColumnShortNames=false"
)

# Average annual hours actually worked per worker (OECD dataflow DF_AVG_ANN_HRS_WKD). The OECD API is not
# used directly: this open copy on GitHub (datasets/hours-worked-by-country) was built from it, one CSV file.
HOURS_URL = "https://raw.githubusercontent.com/datasets/hours-worked-by-country/main/data/hours-worked.csv"

KOSIS_URLS = {
    # "mean_age_first_marriage_region": "https://kosis.kr/openapi/...&apiKey=XXXX&...",
    # "youth_survey_graduation_period": "https://kosis.kr/openapi/...&apiKey=XXXX&...",
}

HEADERS = {"User-Agent": "Mozilla/5.0 (student project; data collection script)"}

# ----------------------------------------------------------------------------
# World Bank
# ----------------------------------------------------------------------------


def wb_country_codes():
    """Return ISO3 codes of real countries (aggregates such as 'World' excluded)."""
    url = "https://api.worldbank.org/v2/country"
    params = {"format": "json", "per_page": 400}
    r = requests.get(url, params=params, headers=HEADERS, timeout=60)
    r.raise_for_status()
    rows = r.json()[1]
    return {c["id"] for c in rows if c["region"]["value"] != "Aggregates"}


def fetch_worldbank(indicator, countries):
    url = f"https://api.worldbank.org/v2/country/all/indicator/{indicator}"
    records, page = [], 1
    while True:
        params = {
            "format": "json",
            "per_page": 20000,
            "date": f"{WB_START}:{WB_END}",
            "page": page,
        }
        r = requests.get(url, params=params, headers=HEADERS, timeout=120)
        r.raise_for_status()
        payload = r.json()
        if len(payload) < 2 or payload[1] is None:
            raise RuntimeError(f"No data returned for {indicator}: {payload[:1]}")
        meta, rows = payload
        records.extend(rows)
        if page >= meta.get("pages", 1):
            break
        page += 1

    df = pd.DataFrame(
        {
            "country": [x["country"]["value"] for x in records],
            "iso3": [x["countryiso3code"] for x in records],
            "year": [int(x["date"]) for x in records],
            "value": [x["value"] for x in records],
        }
    )
    df = df[df["iso3"].isin(countries)].dropna(subset=["value"])
    return df.sort_values(["iso3", "year"]).reset_index(drop=True)


def run_wb():
    countries = wb_country_codes()
    out = {}
    for name, code in WB_INDICATORS.items():
        df = fetch_worldbank(code, countries)
        out[name] = (df, f"World Bank WDI, indicator {code}")
    return out


# ----------------------------------------------------------------------------
# Our World in Data (OECD marriage-age series)
# ----------------------------------------------------------------------------


def fetch_owid(url, name, note):
    r = requests.get(url, headers=HEADERS, timeout=60)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    value_col = [c for c in df.columns if c not in ("Entity", "Code", "Year")][0]
    df = df.rename(
        columns={"Entity": "country", "Code": "iso3", "Year": "year", value_col: "value"}
    )
    df = df[["country", "iso3", "year", "value"]].dropna(subset=["iso3", "value"])
    df = df.sort_values(["iso3", "year"]).reset_index(drop=True)
    return {name: (df, note)}


def run_owid():
    return fetch_owid(OWID_URL, "mean_age_first_marriage_women", "Our World in Data / OECD Family Database")


def run_cmr():
    return fetch_owid(OWID_CMR_URL, "crude_marriage_rate", "Our World in Data / OECD Family Database SF3.1 (marriages per 1,000 people)")


def run_hours_pwt():
    return fetch_owid(OWID_HOURS_URL, "hours_worked_pwt", "Our World in Data / Penn World Table: average annual hours worked per worker")


def run_hours():
    r = requests.get(HOURS_URL, headers=HEADERS, timeout=60)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    df = df.rename(columns={"country_code": "iso3", "hours_per_worker": "value"})
    df = df[["country", "iso3", "year", "value"]].dropna(subset=["iso3", "value"])
    df = df.sort_values(["iso3", "year"]).reset_index(drop=True)
    return {"hours_worked": (df, "OECD average annual hours actually worked per worker (open copy: datasets/hours-worked-by-country)")}


def fetch_kosis(url_template):
    key = os.getenv("KOSIS_KEY")
    if not key:
        raise RuntimeError("KOSIS_KEY is not set. Add it to your .env file.")
    url = re.sub(r"apiKey=[^&]*", lambda m: f"apiKey={key}", url_template)
    r = requests.get(url, headers=HEADERS, timeout=120)
    r.raise_for_status()
    data = r.json()
    if isinstance(data, dict):  # KOSIS returns a dict (with an error code) on failure
        raise RuntimeError(f"KOSIS error response: {data}")
    return pd.DataFrame(data)


def run_kosis():
    if not KOSIS_URLS:
        raise RuntimeError("KOSIS_URLS is empty. Paste URLs generated on the KOSIS site.")
    return {name: (fetch_kosis(url), f"KOSIS Open API ({name})") for name, url in KOSIS_URLS.items()}


# ----------------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------------

SOURCES = {"wb": run_wb, "owid": run_owid, "cmr": run_cmr, "hours_pwt": run_hours_pwt, "hours": run_hours, "kosis": run_kosis}


def main():
    parser = argparse.ArgumentParser(description="Collect project data into ./data/")
    parser.add_argument("--only", choices=SOURCES.keys(), help="run a single source")
    args = parser.parse_args()

    selected = [args.only] if args.only else list(SOURCES)
    meta_path = DATA_DIR / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    failures = []

    for src in selected:
        print(f"[{src}] fetching ...")
        try:
            results = SOURCES[src]()
        except Exception as exc:  # keep going so one failing source does not stop the rest
            print(f"[{src}] FAILED: {exc}")
            failures.append(src)
            continue
        for name, (df, source_note) in results.items():
            path = DATA_DIR / f"{name}.csv"
            df.to_csv(path, index=False, encoding="utf-8-sig")
            meta[name] = {
                "file": path.name,
                "rows": int(len(df)),
                "source": source_note,
                "collected_on": date.today().isoformat(),
            }
            print(f"[{src}] saved {path} ({len(df)} rows)")

    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    if failures:
        print(f"Done with failures in: {', '.join(failures)}")
        sys.exit(1)
    print("Done.")


if __name__ == "__main__":
    main()
