"""Avengers: Doomsday prep - character bios + fan sentiment in one command.

    python doomsday.py            # bios, YouTube comments, then analysis
    python doomsday.py bios       # 1. Wikipedia bios for the revealed cast
    python doomsday.py youtube    # 2. collect trailer comments from YouTube (needs YOUTUBE_API_KEY in .env)
    python doomsday.py analyze    # 3. NLP sentiment on whatever comment data has been collected
    python doomsday.py clips      # 4. animated Instagram carousel (MP4 + PNG) in output/social
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
STEPS = {
    "bios": "doomsday/bios.py",
    "youtube": "doomsday/youtube_scrape.py",
    "analyze": "doomsday/analyze.py",
    "clips": "doomsday/social_clips.py",
}
STEPS = {k: v for k, v in STEPS.items() if (ROOT / v).exists()}  # e.g. the slide maker is optional
DEFAULT = ["bios", "youtube", "analyze"]


def run(step: str) -> bool:
    print(f"\n=== {step.upper()} ===", flush=True)
    return subprocess.run([sys.executable, str(ROOT / STEPS[step])], cwd=ROOT).returncode == 0


def main() -> None:
    wanted = sys.argv[1:] or DEFAULT
    bad = [s for s in wanted if s not in STEPS]
    if bad:
        sys.exit(f"Unknown step(s): {', '.join(bad)}. Choose from: {', '.join(STEPS)}")

    failed = [step for step in wanted if not run(step)]
    if failed:
        print(f"\nDone, but these steps had problems: {', '.join(failed)}")
        sys.exit(1)
    print("\nAll done. Open output/doomsday_report.md for the summary.")


if __name__ == "__main__":
    main()
