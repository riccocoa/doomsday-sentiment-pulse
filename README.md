# Avengers: Doomsday — Fan Pulse

**What do fans actually think of _Avengers: Doomsday_ before it hits theaters (Dec 18, 2026)?**

This project pulls **8,918 YouTube comments** from 8 Doomsday trailer videos, links them to the
**35 revealed cast members**, and scores them with NLP sentiment analysis tuned for how fans actually talk.

## Key findings

| | |
|---|---|
| Overall mood | **46% positive · 41% neutral · 14% negative**, average **+0.19** on a −1 to +1 scale |
| Most talked about | **Doctor Doom** (Robert Downey Jr.) — **929 mentions**, 1.7× more than Thor (558) |
| Most loved (of the big names) | **Cyclops** (James Marsden) — average **+0.35**, 69% positive |
| Biggest surprise | **267 of 376** Professor X mentions are tributes to Patrick Stewart |
| Not mentioned once | Cassie Lang, Namora, Ghost, Mobius, Love |
| Why tuning matters | Doom comments marked negative: **36%** with off-the-shelf VADER → **20%** after tuning for fan-speak |

Full per-character breakdown, example quotes and Wikipedia bios: [`output/doomsday_report.md`](output/doomsday_report.md)

## How it works

```
Wikipedia API ──► cast bios (35 characters)
                                     ╲
YouTube Data API ──► 8,918 comments ──► match to characters ──► VADER sentiment (tuned) ──► report + CSVs
```

1. **Bios** (`doomsday/bios.py`): fetches each revealed character's Wikipedia summary via the MediaWiki API,
   using exact page titles first and search as a fallback (with rate-limit backoff).
2. **Comments** (`doomsday/youtube_scrape.py`): finds the trailer videos and downloads comment threads with the
   YouTube Data API v3.
3. **Matching**: a sentence counts as a mention if it names the character, their hero name or the actor
   (`match_terms` in [`doomsday/cast.json`](doomsday/cast.json)).
4. **Sentiment** (`doomsday/analyze.py`): every sentence is scored with **VADER** (−1 to +1;
   positive ≥ 0.05, negative ≤ −0.05). Scoring per sentence means "Doom looks amazing. Sentry looks awful."
   counts as positive for Doom and negative for Sentry.
5. **Tuning for fan-speak**: out of the box, VADER reads fandom as hate. The lexicon is adjusted so that:
   - 😭 💀, "I'm dead", "we're cooked" → neutral (they usually mean excitement)
   - "insane" → praise; "I hate you 3000" → read as "I love you 3000"
   - plot words ("villain", "fight", "attack") and character names ("Doom", "Doomsday") → neutral
6. **Tributes**: 356 mourning comments ("RIP", "rest in peace") are counted separately and kept out of the
   mood scores, so grief isn't scored as negativity about the film.

## Run it yourself

Requires Python 3.10+ and a free [YouTube Data API key](https://console.cloud.google.com/apis/library/youtube.googleapis.com).

```powershell
git clone <this repo>
cd <repo folder>
copy .env.example .env        # then paste your YOUTUBE_API_KEY into .env
powershell -ExecutionPolicy Bypass -File .\start.ps1 -Script doomsday.py
```

`start.ps1` creates a virtual environment, installs `requirements.txt` and runs the pipeline.
Or run steps individually with `python doomsday.py bios | youtube | analyze`
(on macOS/Linux: `python -m venv .venv && pip install -r requirements.txt`, then the same commands).

## Output files

| File | Contents |
|---|---|
| `output/doomsday_report.md` | Readable report: overall mood, per-video and per-character tables, quotes, bios |
| `output/character_sentiment.csv` | Per character: mentions, tributes, avg sentiment, % positive / negative, example quotes |
| `output/character_sentiment_before_fix.csv` | Same, scored with untuned VADER (for the before/after comparison) |
| `output/doomsday_bios.csv` / `.json` | Wikipedia bios for the revealed cast |

The raw comment text isn't included in this repo (YouTube's terms discourage redistributing it, and
commenter handles in quoted examples are replaced with `@user`); run the pipeline to regenerate it.

## Limitations

- **Rule-based sentiment**: VADER misses sarcasm, and excitement about something dark
  ("Doom is terrifying") can still score negative. Treat scores as a signal, not a verdict.
- **YouTube only**, comments collected **before release**. Trailer commenters aren't all moviegoers.
- **Sources**: 5 of the 8 videos are official Marvel Entertainment uploads; 3 are popular re-uploads
  from other channels.
- **Name matching** can miss nicknames or count unrelated uses of a common word.

## Built with

Python · YouTube Data API v3 · Wikipedia (MediaWiki) API · VADER (`vaderSentiment`) · requests ·
python-dotenv · built with help from Claude

Character bios are from Wikipedia ([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)).
Avengers, Marvel and all characters are trademarks of Marvel. This is an unofficial fan analysis.
