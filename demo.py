"""See what happens in four different weeks. No model needed.

The data checks, the maths, the verdict and the sentences are the real code. I wrote the
model's replies by hand below.

Run:  python3 demo.py
"""
import tempfile
from datetime import date

from selfcheck.data import Stop
from selfcheck.model import ModelError
from selfcheck.report import run

SAMPLE = ("sample/experiment.json", "sample/daily.csv", "sample/team-log.md")
MONDAY = date(2026, 12, 21)
GOOD = {"look_at": ["L2"], "question": "Would smaller photos bring the page load gap back inside its limit?"}
BAD = {"look_at": ["L2"], "question": "Why did the page load gap fall to 90 ms?"}
OFF = ModelError("the local model did not answer")


def scene(title, replies, folder, today=MONDAY, show="all"):
    print(f"\n=== {title}\n")
    replies = iter(replies)

    def model(*_, **__):
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply, None
    try:
        _, text, tries = run(*SAMPLE, folder, today, model=model)
    except Stop as exc:
        print(f"No report. {exc}")
        return
    for number, problems in enumerate(tries, start=1):
        print(f"model, try {number}: " + ("ok" if not problems else "not used, " + "; ".join(problems)))
    print("\n" + (text if show == "all" else "The same verdict and table as before, then:\n" + text[text.index("There's no log pick"):]))


with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
    scene("1. A normal Monday. The model types a wrong number, and it's thrown away", [BAD, GOOD], one)
    scene("2. Run it again with no new data", [], one)
    scene("3. The export broke and the data is a week old", [], two, today=date(2026, 12, 28))
    scene("4. The model is switched off", [OFF, OFF], two, show="end")
