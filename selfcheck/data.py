"""Read the plan and the daily numbers, and decide whether a report should be written at all.

Everything here runs before the model does. If something looks wrong, we stop and say what.
"""
from __future__ import annotations

import csv
import io
import json
import math
from datetime import date, timedelta
from pathlib import Path
from statistics import median


class Stop(Exception):
    """There should be no report. The message says why, in words a teammate can act on."""


def read_text(path, what: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise Stop(f"Can't open the {what} {path}.") from exc
    except UnicodeDecodeError as exc:
        raise Stop(f"Can't read the {what} {path}. Save it again as plain text (for a spreadsheet, CSV UTF-8).") from exc


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def load_plan(path) -> dict:
    """Read the plan and check every field, because a typo here could flip the verdict."""
    try:
        plan = json.loads(read_text(path, "plan"))
    except json.JSONDecodeError as exc:
        raise Stop(f"The plan {path} isn't valid JSON: {exc}") from exc

    def need(ok, message):
        if not ok:
            raise Stop(f"Fix the plan: {message}.")

    need(isinstance(plan, dict), "it should be one JSON object")
    for key in ("name", "test_group", "control_group"):
        need(isinstance(plan.get(key), str) and plan[key].strip(), f"{key} is missing")
    need(plan["test_group"] != plan["control_group"], "the two groups have the same name")
    for key in ("planned_test_share", "max_share_drift", "max_days_old"):
        need(_number(plan.get(key)) and plan[key] >= 0, f"{key} should be a number")
    metrics = plan.get("metrics")
    need(isinstance(metrics, list) and metrics, "list at least one metric")
    for m in metrics:
        need(isinstance(m, dict) and isinstance(m.get("name"), str) and m["name"].strip(), "a metric has no name")
        name = m["name"]
        need(isinstance(m.get("column"), str) and isinstance(m.get("unit"), str), f"{name} needs a column and a unit")
        need(m.get("type") in ("rate", "mean"), f"{name}: type should be rate or mean")
        need(m.get("compare") in ("goal", "control"), f"{name}: compare should be goal or control")
        for key in ("guardrail", "at_least"):
            need(isinstance(m.get(key), bool), f"{name}: {key} should be true or false, without quotes")
        need(type(m.get("decimals")) is int and 0 <= m["decimals"] <= 4, f"{name}: decimals should be 0 to 4")
        need(_number(m.get("limit")), f"{name}: limit should be a number")
        need(round(m["limit"], m["decimals"]) == m["limit"], f"{name}: the limit has more decimals than the report shows")
    need(len({m["name"] for m in metrics}) == len(metrics), "two metrics have the same name")
    return plan


def load_days(path, plan: dict) -> dict:
    """{(date, group): {column: number}} for every row in the CSV."""
    return parse_days(io.StringIO(read_text(path, "data")), plan)


def parse_days(stream, plan: dict) -> dict:
    """Validate a canonical CSV stream, including rows normalized by an adapter."""
    columns = ["visitors"] + sorted({m["column"] for m in plan["metrics"]} - {"visitors"})
    rates = {m["column"] for m in plan["metrics"] if m["type"] == "rate"}
    groups = {plan["test_group"], plan["control_group"]}
    rows = {}
    reader = csv.DictReader(stream)
    try:
        missing = [c for c in ["date", "group", *columns] if c not in (reader.fieldnames or [])]
        if missing:
            raise Stop(f"The data has no column called {', '.join(missing)}.")
        for row in reader:
            line = reader.line_num
            if None in row:
                raise Stop(f"Line {line} of the data has too many columns. Numbers like 1,200 need to be 1200.")
            try:
                day = date.fromisoformat(row["date"])
                values = {c: float(row[c]) for c in columns}
            except (TypeError, ValueError) as exc:
                raise Stop(f"Line {line} of the data has a missing or unreadable value.") from exc
            if row["group"] not in groups:
                raise Stop(f"Line {line} has an unknown group: {row['group']!r}.")
            if any(v < 0 or not math.isfinite(v) for v in values.values()):
                raise Stop(f"Line {line} has a negative or impossible value.")
            for column in sorted(rates):
                if values[column] > values["visitors"]:
                    raise Stop(f"Line {line} has more {column} than visitors.")
            if (day, row["group"]) in rows:
                raise Stop(f"{day} appears twice for the {row['group']} group.")
            rows[(day, row["group"])] = values
    except csv.Error as exc:
        raise Stop(f"Can't read the data. Save it again as CSV UTF-8.") from exc
    if not rows:
        raise Stop("The data file is empty.")
    return rows


def week_ending(last: date) -> list[date]:
    return [last - timedelta(days=n) for n in range(6, -1, -1)]


def finished_days(rows: dict, today: date) -> dict:
    """Leave out today, because it isn't over yet."""
    done = {key: values for key, values in rows.items() if key[0] != today}
    if not done:
        raise Stop("There's no finished day in the data yet.")
    return done


def _missing_data(rows, plan, weeks) -> str | None:
    """Exports often write 0 when a value is missing, and a 0 can hide a crossed limit."""
    days = [day for week in weeks for day in week]
    for group, other in ((plan["test_group"], plan["control_group"]), (plan["control_group"], plan["test_group"])):
        def series(column, who=group):
            return [rows[(day, who)][column] for day in days]

        for metric in [{"column": "visitors", "type": "mean", "compare": "control"}, *plan["metrics"]]:
            column = metric["column"]
            if metric["compare"] == "goal" and group == plan["control_group"]:
                continue   # a goal only looks at the test group
            values = series(column)
            real = [v for v in values if v > 0]
            zeros = [str(day) for day, v in zip(days, values) if v == 0]
            if not zeros:
                continue
            # An average is never really 0. A count can be, if it's usually small.
            usual = median(real or [v for v in series(column, other) if v > 0] or [math.inf])
            if metric["type"] == "mean" or usual >= 10:
                when = "every day" if len(zeros) == len(days) else "on " + ", ".join(zeros)
                return f"{column} is 0 for the {group} group {when}. That looks like missing data."

        for before, after in zip(*weeks):
            a, b = rows[(before, group)]["visitors"], rows[(after, group)]["visitors"]
            if min(a, b) < max(a, b) / 4:
                day = before if a < b else after
                return (f"The {group} group had {min(a, b):,.0f} visitors on {day}, against {max(a, b):,.0f} on the "
                        "same weekday of the other week. That looks like a half-finished export.")
    return None


def check_ready(rows: dict, plan: dict, today: date, last_reported: date | None) -> date:
    """Return the last day to report on, or stop and say what is wrong."""
    last = max(day for day, _ in rows)
    if last > today:
        raise Stop(f"The data runs to {last}, which is after today ({today}).")

    if last_reported and (last - last_reported).days < 7:
        new = max((last - last_reported).days, 0)
        raise Stop(f"Only {new} new days since the last report, which ended {last_reported}. "
                   "A full week needs 7.")

    age = (today - last).days
    if age > plan["max_days_old"]:
        raise Stop(f"The newest data is from {last}, {age} days ago. Check the export first.")

    weeks = (week_ending(last - timedelta(days=7)), week_ending(last))
    groups = (plan["test_group"], plan["control_group"])
    gaps = [f"{day} ({group})" for week in weeks for day in week for group in groups if (day, group) not in rows]
    if gaps:
        raise Stop("Two full weeks are needed. Missing: " + ", ".join(gaps) + ".")

    problem = _missing_data(rows, plan, weeks)
    if problem:
        raise Stop(problem)

    for week in weeks:
        test, control = (sum(rows[(d, g)]["visitors"] for d in week) for g in groups)
        share = 100 * test / (test + control)
        if abs(share - plan["planned_test_share"]) > plan["max_share_drift"]:
            raise Stop(f"The test group got {share:.1f}% of visitors in the week ending {week[-1]}. "
                       f"The plan was {plan['planned_test_share']}%. Fix the split before reading the results.")
    return last
