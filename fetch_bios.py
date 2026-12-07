"""Fetch short bios for Marvel Comics characters from Wikipedia.

Usage:
    python fetch_bios.py                      # reads names from characters.txt
    python fetch_bios.py "Storm" "Black Panther"   # or pass names directly

Writes the results to output/bios.json and output/bios.csv.
No API key is needed.
"""

import csv
import json
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).parent
CHARACTERS_FILE = HERE / "characters.txt"
OUTPUT_DIR = HERE / "output"

API_URL = "https://en.wikipedia.org/w/api.php"
HEADERS = {"User-Agent": "MarvelBiosFetcher/1.0 (personal learning project)"}
DELAY_SECONDS = 1.0  # be polite to Wikipedia between characters


def load_names() -> list[str]:
    """Names from the command line, otherwise from characters.txt."""
    if len(sys.argv) > 1:
        return sys.argv[1:]
    if not CHARACTERS_FILE.exists():
        sys.exit(f"No names given and {CHARACTERS_FILE.name} not found.")
    lines = CHARACTERS_FILE.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


BASE_PARAMS = {
    "action": "query",
    "format": "json",
    "formatversion": 2,
    "redirects": 1,
    "prop": "extracts|info|pageprops",
    "exintro": 1,
    "explaintext": 1,
    "inprop": "url",
    "ppprop": "disambiguation",
}


def api_get(session: requests.Session, params: dict, retries: int = 4) -> dict:
    """GET the Wikipedia API, waiting and retrying if we get rate-limited (HTTP 429)."""
    for attempt in range(retries + 1):
        resp = session.get(API_URL, params={**BASE_PARAMS, **params}, timeout=20)
        if resp.status_code == 429 and attempt < retries:
            wait = int(resp.headers.get("Retry-After", 0)) or 2 ** (attempt + 1)
            print(f"    rate-limited, waiting {wait}s...")
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError("unreachable")


def is_marvel_character(page: dict) -> bool:
    if page.get("missing") or "disambiguation" in page.get("pageprops", {}):
        return False
    return "Marvel" in page.get("extract", "")


def to_result(name: str, page: dict) -> dict:
    return {
        "name": name,
        "title": page.get("title", ""),
        "url": page.get("fullurl", ""),
        "bio": page.get("extract", "").strip(),
        "status": "ok",
    }


def fetch_bio(session: requests.Session, name: str, candidates: list[str] | None = None) -> dict:
    """Find the Wikipedia page for a Marvel character and return its intro.

    `candidates` lets the caller name exact article titles to try first.
    """
    # 1) Try the usual article titles directly, in order of preference.
    candidates = (candidates or []) + [f"{name} (Marvel Comics)", f"{name} (character)", name]
    candidates = list(dict.fromkeys(candidates))  # drop duplicates, keep order
    data = api_get(session, {"titles": "|".join(candidates)})
    query = data.get("query", {})
    # Map each title we asked for to the page it ended up at (after normalizing/redirects).
    resolved = {t: t for t in candidates}
    for step in query.get("normalized", []) + query.get("redirects", []):
        for asked, target in resolved.items():
            if target == step["from"]:
                resolved[asked] = step["to"]
    pages = {p["title"]: p for p in query.get("pages", [])}
    for title in candidates:
        page = pages.get(resolved[title])
        if page and is_marvel_character(page):
            return to_result(name, page)

    # 2) Fall back to a search, taking the first Marvel-related, non-disambiguation hit.
    data = api_get(session, {"generator": "search", "gsrsearch": f"{name} Marvel Comics", "gsrlimit": 5})
    hits = sorted(data.get("query", {}).get("pages", []), key=lambda p: p.get("index", 99))
    for page in hits:
        if is_marvel_character(page):
            return to_result(name, page)

    return {"name": name, "title": "", "url": "", "bio": "", "status": "not found"}


def save(results: list[dict]) -> None:
    OUTPUT_DIR.mkdir(exist_ok=True)
    json_path = OUTPUT_DIR / "bios.json"
    csv_path = OUTPUT_DIR / "bios.csv"

    json_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:  # -sig so Excel reads it right
        writer = csv.DictWriter(f, fieldnames=["name", "title", "url", "bio", "status"])
        writer.writeheader()
        writer.writerows(results)

    print(f"\nSaved {len(results)} bios to:\n  {json_path}\n  {csv_path}")


def main() -> None:
    names = load_names()
    print(f"Fetching {len(names)} character bios from Wikipedia...\n")

    results = []
    with requests.Session() as session:
        session.headers.update(HEADERS)
        for i, name in enumerate(names, 1):
            try:
                result = fetch_bio(session, name)
            except (requests.RequestException, ValueError) as e:
                result = {"name": name, "title": "", "url": "", "bio": "", "status": f"error: {e}"}
            mark = "OK " if result["status"] == "ok" else "-- "
            print(f"[{i}/{len(names)}] {mark}{name} -> {result['title'] or result['status']}")
            results.append(result)
            time.sleep(DELAY_SECONDS)

    save(results)


if __name__ == "__main__":
    main()
