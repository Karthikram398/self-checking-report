"""Put the report together and save it."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from .data import Stop, check_ready, finished_days, load_days, load_plan
from .facts import build_facts, verdict
from .reader import load_log, read_log


def _day(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def last_reported(folder, skip: date | None = None) -> date | None:
    """Reports are named after the last day they cover, so the folder is the memory."""
    dates = []
    for path in Path(folder).glob("*.md"):
        try:
            dates.append(date.fromisoformat(path.stem))
        except ValueError:
            pass
    return max((d for d in dates if d != skip), default=None)


def render(plan, facts, last, reply, log, skipped=0) -> str:
    label, worth_saying = verdict(facts)
    lines = [f"# {plan['name']}: week ending {_day(last)}", "", f"**{label}.**", ""]
    lines += [f"- {f.sentence()}" for f in worth_saying] or ["- Every limit is respected."]
    lines += ["", "| What we track | Last week | This week | Goal or limit | Result |", "| --- | --- | --- | --- | --- |"]
    for f in sorted(facts, key=lambda f: f.ok):
        sign = "at least" if f.at_least else "at most"
        result = ("inside" if f.ok else "**past the limit**") if f.guardrail else ("met" if f.ok else "**missed**")
        lines.append(f"| {f.name} | {f.show(f.before)} | {f.show(f.now)} | {sign} {f.show(f.limit)} | {result} |")
    if any(m["compare"] == "control" for m in plan["metrics"]):
        gaps = ", ".join(m["name"] for m in plan["metrics"] if m["compare"] == "control")
        lines += ["", f"These are differences, the \"{plan['test_group']}\" group minus the "
                      f"\"{plan['control_group']}\" group: {gaps}."]
    if skipped:
        lines += ["", f"Log lines skipped because they don't start with a date like 2026-12-16: {skipped}."]
    if reply is None:
        lines += ["", "There's no log pick or question this week, because the model was off or its reply wasn't usable."]
        return "\n".join(lines) + "\n"
    if reply["look_at"]:
        lines += ["", "## Worth a look in the team log", ""]
        for entry in reply["look_at"]:
            when, text = log[int(entry[1:]) - 1]
            lines.append(f"- {_day(date.fromisoformat(when))}: \"{text}\"")
        lines += ["", "A model picked this, and it tends to pick something even when nothing fits. "
                  "Sharing a week doesn't prove it's the cause."]
    lines += ["", "## A question to start with", "", reply["question"].strip(), "",
              "A model wrote this question and nobody has checked it."]
    return "\n".join(lines) + "\n"


def run(plan_path, data_path, log_path, out_dir, today: date, redo: bool = False, **kwargs):
    """Returns (path, text, tries). Raises data.Stop if there should be no report."""
    plan = load_plan(plan_path)
    rows = finished_days(load_days(data_path, plan), today)
    folder = Path(out_dir) / (re.sub(r"\W+", "-", plan["name"].lower()).strip("-") or "report")
    newest = max(day for day, _ in rows)
    last = check_ready(rows, plan, today, last_reported(folder, skip=newest if redo else None))
    log, skipped = load_log(log_path, last)
    facts = build_facts(rows, plan, last)
    reply, tries = read_log(facts, log, **kwargs)
    text = render(plan, facts, last, reply, log, skipped)
    path = folder / f"{last}.md"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        raise Stop(f"Can't save the report to {path}.") from exc
    return path, text, tries
