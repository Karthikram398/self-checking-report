"""Does the model point at the right line in the team log?

Each made-up week below has a problem and a log. I marked the line a teammate should look at,
or none if nothing in the log fits. Every week runs ten times, with the log in a different order each time. Needs a running model.

Run:  python3 trials.py            all weeks
      python3 trials.py photos     one week
"""
import copy
import random
import sys
import time
from collections import Counter
from datetime import date

from selfcheck.data import load_days, load_plan
from selfcheck.facts import build_facts, verdict
from selfcheck.reader import read_log

LAST = date(2026, 12, 20)
NOISE = ["Free delivery weekend announced to everyone.", "Office closed on Friday afternoon.",
         "New colours for the loyalty card emails."]

# name: (what happened to the shelf group, log lines, the line that fits or None)
WEEKS = {
    "photos": (lambda r: None, "Switched the shelf to larger product photos."),
    "hidden shelf": (lambda r: r.update(load_ms=1135, shelf_adds=r["shelf_adds"] * 0.8),
                     "Moved the shelf below the banner, so phones need to scroll to see it."),
    "help button": (lambda r: r.update(load_ms=1135, support_contacts=r["support_contacts"] * 1.4),
                    "Added a Help button to the top of the shelf."),
    "checkout": (lambda r: r.update(load_ms=1135, orders=r["orders"] * 0.93),
                 "The shelf now opens its own basket, separate from the main one."),
    "nothing fits": (lambda r: r.update(load_ms=1135, orders=r["orders"] * 0.93), None),
    "all fine": (lambda r: r.update(load_ms=1135), None),

    # These played no part in writing the prompt. They check it wasn't just tuned to the weeks above.
    "new: offers": (lambda r: r.update(load_ms=1135, orders=r["orders"] * 0.93), "The shelf stopped showing items on offer."),
    "new: button": (lambda r: r.update(load_ms=1135, shelf_adds=r["shelf_adds"] * 0.8),
                    "Changed the shelf button from Add to View item."),
    "new: server": (lambda r: None, None),
}
NEW_NOISE = ["Public holiday on Wednesday.", "The whole app was slow for an hour on Thursday after a server fault.",
             "Search page redesigned for all customers."]


def trial(name, runs=10):
    change, answer = WEEKS[name]
    plan = load_plan("sample/experiment.json")
    rows = copy.deepcopy(load_days("sample/daily.csv", plan))
    for (day, group), row in rows.items():
        if group == plan["test_group"] and day > date(2026, 12, 13):
            change(row)
    noise = NEW_NOISE if name.startswith("new") else NOISE
    texts, order = noise + ([answer] if answer else []), random.Random(name)
    facts = build_facts(rows, plan, LAST)
    score, picked, started = Counter(), Counter(), time.time()
    for _ in range(runs):
        order.shuffle(texts)
        reply, _ = read_log(facts, [("2026-12-16", text) for text in texts])
        picks = [texts[int(p[1:]) - 1] for p in reply["look_at"]] if reply else None
        right = [answer] if answer else []
        score["no usable reply" if picks is None else "right" if picks == right else
              "right line plus another" if answer in picks else "missed it" if answer else "picked something anyway"] += 1
        picked.update(picks or [])
    print(f"{name} ({verdict(facts)[0]}): {dict(score)}, {(time.time() - started) / runs:.1f}s each")
    for text, count in picked.most_common():
        if text != answer:
            print(f"    {count}x also picked: {text}")


if __name__ == "__main__":
    for week in sys.argv[1:] or WEEKS:
        trial(week)
