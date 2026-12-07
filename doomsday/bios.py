"""Step 1: fetch a Wikipedia bio for every revealed Avengers: Doomsday character.

Reads doomsday/cast.json, writes output/doomsday_bios.csv and .json.
"""

import csv
import json
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fetch_bios import DELAY_SECONDS, HEADERS, fetch_bio  # noqa: E402  reuse the original fetcher

CAST_FILE = Path(__file__).parent / "cast.json"
OUTPUT_DIR = ROOT / "output"
FIELDS = ["character", "real_name", "actor", "status", "wiki_title", "url", "bio", "fetch_status"]


def load_cast() -> list[dict]:
    return json.loads(CAST_FILE.read_text(encoding="utf-8"))["cast"]


def main() -> None:
    cast = load_cast()
    print(f"Fetching bios for {len(cast)} Doomsday characters...\n")
    rows = []
    with requests.Session() as session:
        session.headers.update(HEADERS)
        for i, c in enumerate(cast, 1):
            if c["wiki_titles"]:
                try:
                    r = fetch_bio(session, c["real_name"], c["wiki_titles"])
                except (requests.RequestException, ValueError) as e:
                    r = {"title": "", "url": "", "bio": "", "status": f"error: {e}"}
            else:
                r = {"title": "", "url": "", "bio": "", "status": "no Wikipedia article"}
            rows.append({
                "character": c["character"], "real_name": c["real_name"], "actor": c["actor"],
                "status": c["status"], "wiki_title": r["title"], "url": r["url"],
                "bio": r["bio"], "fetch_status": r["status"],
            })
            mark = "OK " if r["status"] == "ok" else "-- "
            print(f"[{i}/{len(cast)}] {mark}{c['character']} ({c['actor']}) -> {r['title'] or r['status']}")
            time.sleep(DELAY_SECONDS)

    OUTPUT_DIR.mkdir(exist_ok=True)
    (OUTPUT_DIR / "doomsday_bios.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    with (OUTPUT_DIR / "doomsday_bios.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    ok = sum(r["fetch_status"] == "ok" for r in rows)
    print(f"\nGot {ok}/{len(rows)} bios -> output/doomsday_bios.csv")


if __name__ == "__main__":
    main()
