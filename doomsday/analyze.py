"""Step 3: NLP sentiment analysis of the collected comments, per character and overall.

How it works:
  1. Each post/comment is split into sentences.
  2. Each sentence gets a sentiment score from VADER, a rule-based model built for
     social-media text (it understands caps, "!!!", emoji, "not good", etc.).
     Score runs from -1 (very negative) to +1 (very positive).
  3. A sentence that names a character (by name, hero name or actor - see
     match_terms in cast.json) counts toward that character's sentiment.
     Scoring per sentence, not per comment, means "Doom looks amazing. Sentry
     looks awful." gives Doom a positive score and Sentry a negative one. If the
     sentence itself is neutral, the whole comment's score is used instead.
  4. Character and film names are removed from VADER's word list, so "Doom" or
     "Doomsday" never counts as a negative word.
  5. Fan-speak is adjusted before scoring: 😭/💀, "I'm dead", "we're cooked" and plot
     words ("villain", "fighting", "attack") are neutral, "insane" is praise.
  6. Tribute/mourning comments ("RIP", "rest in peace") are counted separately and
     left out of the mood scores.

Reads output/youtube_doomsday.csv (+ output/doomsday_bios.csv if present).
Writes output/comments_scored.csv, output/character_sentiment.csv and
output/doomsday_report.md.
"""

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output"
CAST_FILE = Path(__file__).parent / "cast.json"
INPUT_FILES = [OUT / "youtube_doomsday.csv"]
BIOS_FILE = OUT / "doomsday_bios.csv"

POS, NEG = 0.05, -0.05  # VADER's standard cut-offs for positive / negative

# Movie-fan slang VADER doesn't know (scale is roughly -4 .. +4).
SLANG = {
    "hype": 2.0, "hyped": 2.3, "goated": 2.8, "peak": 2.2, "banger": 2.5, "chills": 1.8,
    "goosebumps": 1.8, "w": 1.5, "fire": 1.5, "kino": 2.5, "cinema": 1.2,
    "mid": -1.6, "slop": -2.5, "cringe": -2.0, "fatigue": -1.8,
    "flop": -2.4, "bomb": -1.8, "overstuffed": -1.8, "bloated": -1.8, "l": -1.5,
    "nostalgia-bait": -1.6, "cash-grab": -2.2, "cashgrab": -2.2,
    # Filler words VADER over-scores in casual writing ("looks awful honestly" came out neutral).
    "honestly": 0.0, "literally": 0.0, "alone": 0.0,
    # Hype words that VADER reads as negative ("that confrontation is going to be insane").
    "insane": 1.5, "insanely": 1.5, "crazy": 0.0, "terrifying": 0.0, "menacing": 0.0, "scary": 0.0,
}

# Plot vocabulary: in a superhero movie, "villain", "fighting Doom", "attack" and
# "death" describe the story, not how someone feels about the film. Made neutral.
PLOT_WORDS = """
villain villains fight fights fighting fought battle battles battling attack attacks attacked
evil death deaths die dies died dying kill kills killed killing war wars destroy destroys destroyed
hell doomed stopped blocked crying cried threat threats enemy enemies defeat defeated weapon weapons
dark darker darkest traumatized stressed disguised exaggerated danger dangerous revenge
""".split()
SLANG.update({w: 0.0 for w in PLOT_WORDS})

STOPWORDS = set("""
a about above after again against all am an and any are aren't as at be because been before being below
between both but by can can't cannot could couldn't did didn't do does doesn't doing don't down during each
few for from further had hadn't has hasn't have haven't having he he'd he'll he's her here here's hers herself
him himself his how how's i i'd i'll i'm i've if in into is isn't it it's its itself let's me more most mustn't
my myself no nor not of off on once only or other ought our ours ourselves out over own same shan't she she'd
she'll she's should shouldn't so some such than that that's the their theirs them themselves then there there's
these they they'd they'll they're they've this those through to too under until up very was wasn't we we'd we'll
we're we've were weren't what what's when when's where where's which while who who's whom why why's with won't
would wouldn't you you'd you'll you're you've your yours yourself yourselves just like get got one also really
think going will even know see much still would well way thing things lot gonna dont im people movie movies film
films https http www com amp gt deleted removed yeah yes oh make made want back first going time
""".split())

# Split into sentences, and also at "but" / ";" so "Doom looks great but Sentry
# looks awful" scores each half separately.
# Fan-speak that VADER reads literally. Applied only to the copy of the text that gets
# scored - quotes in the report stay exactly as people wrote them.
FAN_SPEAK = [
    # 😭 💀 🥀 mostly mean "I'm laughing / overwhelmed", not sadness: make them neutral.
    (re.compile("[\U0001F62D\U0001F480☠\U0001F940]️?"), " "),
    # "I'm crying / dead / screaming", "we're cooked", "no way" = reactions, not opinions.
    (re.compile(r"\b(?:i'?m|im|i am|we'?re|were|we are)\s+(?:literally\s+)?"
                r"(?:crying|dead|deceased|screaming|cooked|done)\b", re.I), " "),
    (re.compile(r"\bcan'?t breathe\b|\bno way\b", re.I), " "),
    # Endgame callback: "I hate you 3000" is affectionate.
    (re.compile(r"\bhate you 3000\b", re.I), "love you 3000"),
]

# Mourning / tribute language. Grief isn't an opinion of the film, so these sentences are
# counted separately instead of dragging a character's score down.
TRIBUTE = re.compile(r"\b(?:rip|r\.i\.p\.?|rest in peace|rest easy|rest well|gone too soon|"
                     r"we(?:'ll| will) miss (?:you|him|her)|in loving memory|passed away)\b", re.I)


def fan_normalize(text: str) -> str:
    for rx, repl in FAN_SPEAK:
        text = rx.sub(repl, text)
    return text


SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+|;\s*|,?\s+\bbut\b\s+", re.IGNORECASE)
URL = re.compile(r"https?://\S+")


def label(score: float) -> str:
    return "positive" if score >= POS else "negative" if score <= NEG else "neutral"


def build_matchers(cast: list[dict]) -> dict[str, re.Pattern]:
    matchers = {}
    for c in cast:
        terms = sorted(c["match_terms"], key=len, reverse=True)
        alt = "|".join(re.escape(t) for t in terms)
        matchers[c["character"]] = re.compile(rf"(?<![\w-])(?:{alt})(?![\w-])", re.IGNORECASE)
    return matchers


def snippet(text: str, n: int = 220) -> str:
    text = " ".join(text.split())
    text = re.sub(r"@[\w.\-]+", "@user", text)   # hide other commenters' handles in quoted examples
    return text if len(text) <= n else text[: n - 1] + "…"


def main() -> None:
    inputs = [p for p in INPUT_FILES if p.exists()]
    if not inputs:
        sys.exit("No comment data found - run the YouTube step first.")

    cast_data = json.loads(CAST_FILE.read_text(encoding="utf-8"))
    cast = cast_data["cast"]
    matchers = build_matchers(cast)
    film_re = re.compile(r"\b(?:" + "|".join(map(re.escape, cast_data["film_terms"])) + r")\b", re.I)

    vader = SentimentIntensityAnalyzer()
    vader.lexicon.update(SLANG)
    # Names aren't opinions: VADER scores words like "doom", "doomsday", "ghost" and
    # "beast" as negative, which would make every mention of those characters look bad.
    name_words = {w.lower() for t in cast_data["film_terms"] + [m for c in cast for m in c["match_terms"]]
                  for w in re.findall(r"[\w'-]+", t)}
    for w in name_words:
        for form in (w, w + "s", w + "'s"):   # "Doom", "Dooms", "Doom's"
            vader.lexicon.pop(form, None)

    items = []
    for p in inputs:
        with p.open(encoding="utf-8-sig") as f:
            items += list(csv.DictReader(f))
    print(f"Analyzing {len(items)} posts and comments from {', '.join(p.name for p in inputs)}...")

    per_char = defaultdict(list)           # character -> [(sentence score, item, sentence)]
    item_scores, words = [], Counter()

    for it in items:
        body = f"{it['title']}. {it['text']}" if it["kind"] == "post" else it["text"]
        body = URL.sub("", body)
        sentences = [s.strip() for s in SENTENCE_SPLIT.split(body) if s.strip()]
        if not sentences:
            continue
        sent_scores = [vader.polarity_scores(fan_normalize(s))["compound"] for s in sentences]
        overall = vader.polarity_scores(fan_normalize(body))["compound"]
        tribute = bool(TRIBUTE.search(body))
        mentioned = set()
        for s, sc in zip(sentences, sent_scores):
            # A neutral sentence ("Steve is back.") often carries the mood of the
            # rest of the comment ("I love it."), so fall back to the comment's score.
            char_score = sc if label(sc) != "neutral" else overall
            for name, rx in matchers.items():
                if rx.search(s):
                    per_char[name].append((char_score, it, s, tribute))
                    mentioned.add(name)
        item_scores.append({**it, "sentiment": round(overall, 3),
                            "label": "tribute" if tribute else label(overall),
                            "mentions_film": bool(film_re.search(body)),
                            "characters": "; ".join(sorted(mentioned))})
        tokens = [w for w in re.findall(r"[a-z][a-z'\-]+", body.lower()) if w not in STOPWORDS and len(w) > 2]
        words.update(tokens)
        words.update(f"{a} {b}" for a, b in zip(tokens, tokens[1:]))

    if not item_scores:
        sys.exit("No text to analyze.")

    # --- per-item scores ---
    with (OUT / "comments_scored.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(item_scores[0].keys()))
        w.writeheader()
        w.writerows(item_scores)

    # --- per-character summary ---
    bios = {}
    if BIOS_FILE.exists():
        with BIOS_FILE.open(encoding="utf-8-sig") as f:
            bios = {r["character"]: r for r in csv.DictReader(f)}

    summary = []
    for c in cast:
        all_hits = per_char.get(c["character"], [])
        hits = [h for h in all_hits if not h[3]]   # opinions only; tributes counted separately
        scores = [h[0] for h in hits]
        row = {
            "character": c["character"], "actor": c["actor"], "cast_status": c["status"],
            "mentions": len(all_hits), "tributes": len(all_hits) - len(hits),
            "avg_sentiment": round(mean(scores), 3) if scores else "",
            "pct_positive": round(100 * sum(s >= POS for s in scores) / len(scores)) if scores else "",
            "pct_negative": round(100 * sum(s <= NEG for s in scores) / len(scores)) if scores else "",
            "most_positive": "", "most_negative": "",
        }
        if hits:
            best, worst = max(hits, key=lambda h: h[0]), min(hits, key=lambda h: h[0])
            row["most_positive"] = f"{snippet(best[2])} ({best[1]['permalink']})"
            row["most_negative"] = f"{snippet(worst[2])} ({worst[1]['permalink']})"
        summary.append(row)
    summary.sort(key=lambda r: r["mentions"], reverse=True)

    with (OUT / "character_sentiment.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        w.writeheader()
        w.writerows(summary)

    # --- overall + report ---
    opinions = [i for i in item_scores if i["label"] != "tribute"]
    n_tribute = len(item_scores) - len(opinions)
    all_scores = [i["sentiment"] for i in opinions] or [0.0]
    counts = Counter(i["label"] for i in opinions)
    n = max(len(opinions), 1)
    by_platform, by_source = defaultdict(list), defaultdict(list)
    for i in opinions:
        by_platform[i.get("platform") or "youtube"].append(i["sentiment"])
        by_source[(i.get("source") or "").replace("|", "/")].append(i["sentiment"])
    nice = {"youtube": "YouTube"}
    platforms = " and ".join(nice.get(p, p) for p in sorted(by_platform))

    lines = [
        f"# Avengers: Doomsday - {platforms} sentiment report", "",
        f"Analyzed **{len(item_scores)}** {platforms} posts and comments.", "",
        "## Overall mood", "",
        f"- Average sentiment: **{mean(all_scores):+.2f}** (scale -1 to +1)",
        f"- {n_tribute} tribute/mourning comments (\"RIP\", \"rest in peace\"...) are counted separately "
        "and left out of the mood scores, since grief isn't an opinion of the film.",
        f"- Positive: {100 * counts['positive'] / n:.0f}%  |  Neutral: {100 * counts['neutral'] / n:.0f}%"
        f"  |  Negative: {100 * counts['negative'] / n:.0f}%", "",
        *([f"- {nice.get(p, p)}: {len(v)} items, average {mean(v):+.2f}" for p, v in sorted(by_platform.items())] + [""]
          if len(by_platform) > 1 else []),
        "| Where | Items | Avg sentiment |", "|---|---:|---:|",
        *[f"| {s} | {len(v)} | {mean(v):+.2f} |" for s, v in sorted(by_source.items(), key=lambda kv: -len(kv[1]))],
        "", "## Characters people talk about most", "",
        "| Character | Actor | Mentions | Tributes | Avg sentiment | % positive | % negative |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]

    def f(v, spec):  # format a number, or show a dash when there's nothing to score
        return format(v, spec) if v != "" else "-"

    for r in summary:
        if r["mentions"]:
            lines.append(f"| {r['character']} | {r['actor']} | {r['mentions']} | {r['tributes']} "
                         f"| {f(r['avg_sentiment'], '+.2f')} | {f(r['pct_positive'], 'd')}% | {f(r['pct_negative'], 'd')}% |")
    silent = [r["character"] for r in summary if not r["mentions"]]
    if silent:
        lines += ["", f"Not mentioned at all: {', '.join(silent)}."]

    lines += ["", "## Most common words and phrases", "",
              ", ".join(f"{w} ({c})" for w, c in words.most_common(40)), "",
              "## Character profiles", ""]
    for r in summary:
        bio = bios.get(r["character"], {})
        first_para = (bio.get("bio") or "").split("\n")[0]
        lines += [f"### {r['character']} - {r['actor']}" + (" *(caveated)*" if r["cast_status"] == "caveated" else ""), ""]
        if first_para:
            lines += [snippet(first_para, 600), "", f"Source: {bio.get('url', '')}", ""]
        if r["mentions"]:
            lines += [f"**Fans:** {r['mentions']} mentions ({r['tributes']} tributes), average sentiment "
                      f"{f(r['avg_sentiment'], '+.2f')} ({f(r['pct_positive'], 'd')}% positive, "
                      f"{f(r['pct_negative'], 'd')}% negative)", "",
                      f"- Most positive: {r['most_positive']}", f"- Most negative: {r['most_negative']}", ""]
        else:
            lines += ["**Fans:** no mentions found.", ""]

    lines += ["---", "",
              "*How to read this: scores come from VADER, an automated rule-based model, adjusted for "
              "fan-speak (😭 💀, \"I'm dead\", \"we're cooked\" and \"I hate you 3000\" are not read as "
              "negative). It still misses sarcasm, and excitement about something dark "
              "(\"Doom is terrifying\") can score as negative. Treat the numbers as a rough signal "
              "and check the example quotes.*"]
    (OUT / "doomsday_report.md").write_text("\n".join(lines), encoding="utf-8")

    print(f"\nOverall average sentiment: {mean(all_scores):+.2f}  "
          f"({100 * counts['positive'] / n:.0f}% positive, {100 * counts['negative'] / n:.0f}% negative, "
          f"{n_tribute} tributes set aside)")
    print("Top characters by mentions:")
    for r in summary[:10]:
        if r["mentions"]:
            print(f"  {r['character']:<32} {r['mentions']:>5} mentions   avg {f(r['avg_sentiment'], '+.2f')}"
                  f"   tributes {r['tributes']}")
    print("\nSaved: output/comments_scored.csv, output/character_sentiment.csv, output/doomsday_report.md")


if __name__ == "__main__":
    main()
