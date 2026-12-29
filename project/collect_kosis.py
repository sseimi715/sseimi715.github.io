"""
collect_kosis.py  -  Downloads KOSIS (Statistics Korea) tables into raw CSV files

Reads kosis_urls.json, a small file that maps a short name to the Open API URL of one KOSIS table,
and saves every table as data/kosis_<name>.csv (one row per value, as KOSIS returns it).

How to get a URL
  KOSIS Open API site > Statistics data > pick the table and the items > "Generate URL" > JSON.
  Paste it into kosis_urls.json and replace the value after "apiKey=" with YOUR_KEY.
  The real key is read from the environment variable KOSIS_KEY, so it is never stored in the repository.

Setup
  pip install pandas requests python-dotenv   (python-dotenv is optional)
  KOSIS_KEY=your_key in a .env file, or, in Google Colab, store it under "Secrets" and run
      os.environ["KOSIS_KEY"] = userdata.get("KOSIS_KEY")
  before this script.

Usage
  python collect_kosis.py                    # every entry in kosis_urls.json
  python collect_kosis.py graduation_period  # one entry

Notes
  - The URL must ask for JSON with valid syntax (jsonVD=Y), which the "Generate URL" page adds.
  - KOSIS answers with an error object (err, errMsg) when the key or a parameter is wrong.
  - After downloading, the script prints the distinct labels of every *_NM column. These labels are what
    the cleaning step uses to pick the right rows (for example the sex or the education level).
"""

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
except ImportError:
    pass

DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)
URL_FILE = Path("kosis_urls.json")
HEADERS = {"User-Agent": "Mozilla/5.0 (student project; data collection script)"}


def fetch_table(url_template):
    key = os.getenv("KOSIS_KEY")
    if not key:
        raise RuntimeError("KOSIS_KEY is not set (see Setup at the top of this script).")
    url = re.sub(r"apiKey=[^&]*", lambda m: f"apiKey={key}", url_template)
    r = requests.get(url, headers=HEADERS, timeout=120)
    r.raise_for_status()
    try:
        data = r.json()
    except ValueError:
        raise RuntimeError("KOSIS did not return valid JSON. Add jsonVD=Y to the URL. Start of the answer: " + r.text[:200])
    if isinstance(data, dict):  # an error object, for example {"err": "20", "errMsg": "..."}
        raise RuntimeError(f"KOSIS error: {data}")
    return pd.DataFrame(data)


def describe(df):
    """Print what the table contains, so the right rows can be chosen later."""
    print(f"  {len(df)} rows; columns: {list(df.columns)}")
    if "PRD_DE" in df.columns:
        print(f"  periods: {df['PRD_DE'].min()} to {df['PRD_DE'].max()}")
    for col in [c for c in df.columns if c.endswith("_NM")]:
        values = list(df[col].dropna().unique())
        shown = values[:12] + (["..."] if len(values) > 12 else [])
        print(f"  {col}: {shown}")


def main():
    if not URL_FILE.exists():
        sys.exit(f"{URL_FILE} not found. Create it first (see How to get a URL at the top).")
    urls = json.loads(URL_FILE.read_text(encoding="utf-8"))
    wanted = sys.argv[1:] or list(urls)

    meta_path = DATA_DIR / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    failures = []

    for name in wanted:
        if name not in urls:
            print(f"[{name}] not in {URL_FILE}")
            failures.append(name)
            continue
        print(f"[{name}] fetching ...")
        try:
            df = fetch_table(urls[name])
        except Exception as exc:
            print(f"[{name}] FAILED: {exc}")
            failures.append(name)
            continue
        path = DATA_DIR / f"kosis_{name}.csv"
        df.to_csv(path, index=False, encoding="utf-8-sig")
        meta[f"kosis_{name}"] = {
            "file": path.name,
            "rows": int(len(df)),
            "source": "KOSIS Open API (" + (df["TBL_NM"].iloc[0] if "TBL_NM" in df.columns and len(df) else name) + ")",
            "collected_on": date.today().isoformat(),
        }
        print(f"[{name}] saved {path}")
        describe(df)

    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    if failures:
        sys.exit(f"Failed: {', '.join(failures)}")


if __name__ == "__main__":
    main()
