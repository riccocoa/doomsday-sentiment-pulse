"""Step 2 (YouTube): collect comments from Avengers: Doomsday trailer videos.

Uses Google's official YouTube Data API v3. Needs a free API key in .env:

    YOUTUBE_API_KEY=...

Quota: a free key gets 10,000 units a day. Each search costs 100 units and each
page of 100 comments costs 1, so the default settings use roughly 300-500 units.

Writes output/youtube_doomsday.csv (one row per comment or reply), which the
analysis step reads.
"""

import csv
import os
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_FILE = ROOT / "output" / "youtube_doomsday.csv"
API = "https://www.googleapis.com/youtube/v3"

# --- Settings you can change ---------------------------------------------
SEARCH_QUERIES = ["Avengers Doomsday official trailer", "Avengers Doomsday teaser trailer"]
VIDEOS_PER_QUERY = 5           # top results per search
EXTRA_VIDEO_IDS = []           # add specific videos, e.g. ["dQw4w9WgXcQ"] (the part after watch?v=)
PREFER_CHANNEL = "Marvel"      # results from channels with this in their name are kept first
COMMENT_PAGES_PER_VIDEO = 5    # 100 comments per page
COMMENT_ORDER = "relevance"    # "relevance" (top comments) or "time" (newest first)
# -------------------------------------------------------------------------

FIELDS = ["platform", "kind", "id", "post_id", "source", "created_utc", "score", "title", "text", "permalink"]


def api_get(session: requests.Session, endpoint: str, params: dict) -> dict:
    resp = session.get(f"{API}/{endpoint}", params=params, timeout=30)
    if resp.status_code == 403:
        reason = resp.json().get("error", {}).get("errors", [{}])[0].get("reason", "")
        if reason == "commentsDisabled":
            return {"items": [], "_disabled": True}
        if reason in ("quotaExceeded", "dailyLimitExceeded"):
            sys.exit("YouTube daily quota used up - try again tomorrow (it resets at midnight Pacific time).")
    if resp.status_code == 400 and "API key not valid" in resp.text:
        sys.exit("YouTube rejected the API key - check YOUTUBE_API_KEY in .env.")
    resp.raise_for_status()
    return resp.json()


def find_videos(session: requests.Session) -> list[dict]:
    videos = {}
    for q in SEARCH_QUERIES:
        data = api_get(session, "search", {"part": "snippet", "q": q, "type": "video",
                                           "maxResults": VIDEOS_PER_QUERY, "order": "relevance"})
        for item in data.get("items", []):
            vid = item["id"]["videoId"]
            videos.setdefault(vid, {"id": vid, "title": item["snippet"]["title"],
                                    "channel": item["snippet"]["channelTitle"]})
    if EXTRA_VIDEO_IDS:
        data = api_get(session, "videos", {"part": "snippet", "id": ",".join(EXTRA_VIDEO_IDS)})
        for item in data.get("items", []):
            videos.setdefault(item["id"], {"id": item["id"], "title": item["snippet"]["title"],
                                           "channel": item["snippet"]["channelTitle"]})
    # Official channel first, then everything else.
    return sorted(videos.values(), key=lambda v: PREFER_CHANNEL.lower() not in v["channel"].lower())


def row(kind: str, c: dict, cid: str, video: dict) -> dict:
    s = c["snippet"]
    return {
        "platform": "youtube", "kind": kind, "id": cid, "post_id": video["id"],
        "source": f"{video['channel']}: {video['title']}",
        "created_utc": s.get("publishedAt", ""), "score": s.get("likeCount", 0),
        "title": video["title"], "text": s.get("textOriginal", ""),
        "permalink": f"https://www.youtube.com/watch?v={video['id']}&lc={cid}",
    }


def main() -> None:
    load_dotenv(ROOT / ".env")
    key = os.getenv("YOUTUBE_API_KEY")
    if not key:
        sys.exit("YOUTUBE_API_KEY not set - add it to the .env file in the project folder.")

    rows = []
    with requests.Session() as session:
        session.params = {"key": key}
        videos = find_videos(session)
        print(f"Found {len(videos)} videos.\n")
        for v in videos:
            print(f"{v['channel']}: {v['title']}")
            page_token, n = None, 0
            for _ in range(COMMENT_PAGES_PER_VIDEO):
                params = {"part": "snippet,replies", "videoId": v["id"], "maxResults": 100,
                          "order": COMMENT_ORDER, "textFormat": "plainText"}
                if page_token:
                    params["pageToken"] = page_token
                data = api_get(session, "commentThreads", params)
                if data.get("_disabled"):
                    print("  comments are turned off")
                    break
                for t in data.get("items", []):
                    top = t["snippet"]["topLevelComment"]
                    rows.append(row("comment", top, top["id"], v))
                    for r in t.get("replies", {}).get("comments", []):
                        rows.append(row("reply", r, r["id"], v))
                    n += 1 + len(t.get("replies", {}).get("comments", []))
                page_token = data.get("nextPageToken")
                if not page_token:
                    break
                time.sleep(0.2)
            print(f"  {n} comments")

    OUTPUT_FILE.parent.mkdir(exist_ok=True)
    with OUTPUT_FILE.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"\nSaved {len(rows)} comments -> {OUTPUT_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
