"""Replay two ways to close a latency gap using only the fictional sample."""
from datetime import date
from pathlib import Path

from selfcheck.data import check_ready, load_days, load_plan, week_ending
from selfcheck.facts import build_facts, verdict

SAMPLE = Path(__file__).parent / "sample"
# An illustrative budget for this exercise, separate from the original experiment.
BUDGET = {"name": "shelf load time", "column": "load_ms", "type": "mean",
          "unit": "ms", "decimals": 0, "compare": "goal", "guardrail": True,
          "at_least": False, "limit": 1200}


def replay():
    plan = load_plan(SAMPLE / "experiment.json")
    rows = load_days(SAMPLE / "daily.csv", plan)
    today = date(2026, 12, 21)  # Monday following the last day of the fixture
    last = check_ready(rows, plan, today, None)
    week = week_ending(last)
    cases = [
        ("Original sample", None, 0),
        ("Shelf faster", plan["test_group"], -60),
        ("Control slower", plan["control_group"], 60),
    ]
    for name, group, shift in cases:
        # Apply a constant shift to every daily average in one arm this week.
        scenario = rows.copy()
        if group is not None:
            for day in week:
                row = rows[day, group]
                scenario[day, group] = dict(row, load_ms=row["load_ms"] + shift)
        facts = build_facts(scenario, plan, last)
        gap = next(f for f in facts if f.name == "page load gap")
        shelf, = build_facts(scenario, dict(plan, metrics=[BUDGET]), last)
        yield name, shelf, gap, verdict(facts)[0], verdict([*facts, shelf])[0]


if __name__ == "__main__":
    print("| Scenario | Shelf mean | Gap | Original plan | With 1,200 ms budget |")
    print("| --- | ---: | ---: | --- | --- |")
    for name, shelf, gap, original, revised in replay():
        print(f"| {name} | {shelf.show(shelf.now)} | {gap.show(gap.now)} | {original} | {revised} |")
