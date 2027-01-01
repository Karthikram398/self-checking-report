import argparse
import sys
from datetime import date

from .data import Stop
from .report import run

SAMPLE = ("sample/experiment.json", "sample/daily.csv", "sample/team-log.md")


def main() -> int:
    p = argparse.ArgumentParser(prog="python3 -m selfcheck", description="Write this week's experiment report.")
    p.add_argument("--sample", action="store_true", help="use the made-up sample, as if today were 21 Dec 2026")
    p.add_argument("--plan", help="your goals and limits (.json)")
    p.add_argument("--data", help="your daily totals (.csv)")
    p.add_argument("--log", help="your team log (optional)")
    p.add_argument("--out", default="reports")
    p.add_argument("--today", type=date.fromisoformat, default=date.today(), help="YYYY-MM-DD, for older data")
    p.add_argument("--redo", action="store_true", help="write this week's report again")
    a = p.parse_args()
    if a.sample:
        (a.plan, a.data, a.log), a.today = SAMPLE, date(2026, 12, 21)
    elif not (a.plan and a.data):
        p.error("give --plan and --data, or use --sample")
    try:
        path, text, tries = run(a.plan, a.data, a.log, a.out, a.today, redo=a.redo)
    except Stop as exc:
        print(f"No report. {exc}")
        return 2
    print(text)
    for number, problems in enumerate(tries, start=1):
        print(f"model, try {number}: " + ("ok" if not problems else "; ".join(problems)))
    print(f"saved {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
