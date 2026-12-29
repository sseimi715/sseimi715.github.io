"""
build_sido_map.py  -  Builds data/sido.geojson, a small base map of the 17 first-level regions of Korea (sido)

Source of the boundaries
  github.com/southkorea/southkorea-maps, file kostat/2018/json/skorea-provinces-2018-geo.json
  (provincial boundaries published by Statistics Korea, 2018 edition). Check the licence of that repository
  before reusing the file outside this project.

What the script does
  1. downloads the full boundary file (about 7.5 MB, too heavy for a web page);
  2. simplifies the outlines (tolerance 0.006 degrees, about 600 m), which is plenty for a national map;
  3. keeps three properties per region:
       name_kor  the region name as KOSIS writes it today (Gangwon and Jeonbuk were renamed after 2018),
       region    the English name used in the charts,
       code      the boundary file's own code;
  4. writes data/sido.geojson (about 90 KB) and records it in data/meta.json.

Usage
  pip install shapely requests
  python build_sido_map.py
"""

import json
from datetime import date
from pathlib import Path

import requests
from shapely.geometry import mapping, shape

URL = ("https://raw.githubusercontent.com/southkorea/southkorea-maps/master/"
       "kostat/2018/json/skorea-provinces-2018-geo.json")
TOLERANCE = 0.006          # degrees
DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)

# the 2018 file uses the old names; KOSIS uses the new special-autonomous-province names
KOSIS_NAME = {"강원도": "강원특별자치도", "전라북도": "전북특별자치도"}
ENGLISH = {
    "서울특별시": "Seoul", "부산광역시": "Busan", "대구광역시": "Daegu", "인천광역시": "Incheon",
    "광주광역시": "Gwangju", "대전광역시": "Daejeon", "울산광역시": "Ulsan", "세종특별자치시": "Sejong",
    "경기도": "Gyeonggi", "강원도": "Gangwon", "충청북도": "North Chungcheong", "충청남도": "South Chungcheong",
    "전라북도": "Jeonbuk", "전라남도": "South Jeolla", "경상북도": "North Gyeongsang",
    "경상남도": "South Gyeongsang", "제주특별자치도": "Jeju",
}


def round_coords(coords, digits=4):
    if isinstance(coords[0], (int, float)):
        return [round(coords[0], digits), round(coords[1], digits)]
    return [round_coords(c, digits) for c in coords]


def main():
    r = requests.get(URL, timeout=120)
    r.raise_for_status()
    full = r.json()

    features = []
    for f in full["features"]:
        old_name = f["properties"]["name"]
        geom = shape(f["geometry"]).simplify(TOLERANCE, preserve_topology=True)
        features.append({
            "type": "Feature",
            "properties": {"name_kor": KOSIS_NAME.get(old_name, old_name), "region": ENGLISH[old_name],
                           "code": f["properties"]["code"]},
            "geometry": {"type": geom.geom_type, "coordinates": round_coords(mapping(geom)["coordinates"])},
        })

    path = DATA_DIR / "sido.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": features},
                               ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    meta_path = DATA_DIR / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta["sido_boundaries"] = {
        "file": path.name,
        "rows": len(features),
        "source": "Statistics Korea (KOSTAT) 2018 provincial boundaries via southkorea/southkorea-maps, simplified",
        "collected_on": date.today().isoformat(),
    }
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"saved {path} ({path.stat().st_size} bytes, {len(features)} regions)")


if __name__ == "__main__":
    main()
