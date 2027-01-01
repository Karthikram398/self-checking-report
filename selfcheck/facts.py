"""Do the maths, reach the verdict and write every sentence that has a number in it. No model."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .data import week_ending


@dataclass
class Fact:
    name: str        # what the report calls it
    guardrail: bool  # True: a limit we must not cross. False: a goal we want to reach.
    unit: str
    decimals: int
    now: float
    before: float
    limit: float
    at_least: bool   # True: good means at or above the limit

    @property
    def ok(self) -> bool:
        return self.now >= self.limit if self.at_least else self.now <= self.limit

    def show(self, value: float) -> str:
        places = self.decimals
        # 100.4 against a limit of 100 would read as "100, limit 100". Add decimals until it doesn't.
        while value != self.limit and places < 6 and f"{value:.{places}f}" == f"{self.limit:.{places}f}":
            places += 1
        number = f"{round(value, places) + 0.0:,.{places}f}"   # + 0.0 turns -0.0 into 0.0
        return f"{number}%" if self.unit == "%" else f"{number} {self.unit}"

    def sentence(self) -> str:
        now, before = self.show(self.now), self.show(self.before)
        move = f"stayed at {now}" if now == before else f"went from {before} last week to {now} this week"
        if self.guardrail:
            end = "inside" if self.ok else "past"
            return f"The {self.name} {move}, {end} its limit of {self.show(self.limit)}."
        end = "meets" if self.ok else "misses"
        return f"The {self.name} {move}. That {end} the goal of {self.show(self.limit)}."


def _value(rows, days, group, metric) -> float:
    visitors = sum(rows[(d, group)]["visitors"] for d in days)
    if metric["type"] == "rate":   # add up the week, then divide. Averaging daily rates is wrong.
        return 100 * sum(rows[(d, group)][metric["column"]] for d in days) / visitors
    return sum(rows[(d, group)][metric["column"]] * rows[(d, group)]["visitors"] for d in days) / visitors


def build_facts(rows: dict, plan: dict, last: date) -> list[Fact]:
    def judged(metric, days):
        test = _value(rows, days, plan["test_group"], metric)
        if metric["compare"] == "goal":
            return round(test, 6)
        return round(test - _value(rows, days, plan["control_group"], metric), 6)

    return [Fact(name=m["name"], guardrail=m["guardrail"], unit=m["unit"], decimals=m["decimals"],
                 now=judged(m, week_ending(last)), before=judged(m, week_ending(last - timedelta(days=7))),
                 limit=m["limit"], at_least=m["at_least"]) for m in plan["metrics"]]


def verdict(facts: list[Fact]) -> tuple[str, list[Fact]]:
    """The verdict, and the metrics worth a sentence, most urgent first."""
    crossed = [f for f in facts if f.guardrail and not f.ok]
    missed = [f for f in facts if not f.guardrail and not f.ok]
    met = [f for f in facts if not f.guardrail and f.ok]
    label = "Stop and look" if crossed else "Not there yet" if missed else "On track"
    return label, crossed + missed + met
