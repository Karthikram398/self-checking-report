# Self-Checking Report

A grocery team is deciding whether to expand its “Buy Again” shelf. Enough shoppers use it to meet the goal, but the page takes longer to load. **I’d pause the rollout.** The team agreed to accept at most 100 ms of extra wait. The gap is 143 ms.

I built this weekly A/B report to help an experiment owner decide what to investigate before the next rollout. Python checks the export, calculates the metrics and writes the verdict. An optional local model suggests where to look in the team log. If it fails, the team still gets the same numbers and verdict.

This is a prototype with fictional data. You can [replay the decision](#when-a-smaller-gap-misleads) without a model or [see how the AI failed](#what-went-wrong-on-the-way).

![Workflow. Daily numbers come in. If there isn't a full, fresh week, there's no report and it says why. Otherwise Python writes the numbers and the verdict, a local model reads the team log, and the report goes out. If the model is off, the report still goes out.](docs/workflow.png)

## Run the sample

You need Python 3.10 or newer. There is nothing to install.

```sh
git clone https://github.com/Karthikram398/self-checking-report.git
cd self-checking-report
python3 demo.py
```

Half the visitors see the shelf. The others are the control group. The report opens with this decision.

> **Stop and look.**
>
> - The page load gap went from 58 ms last week to 143 ms this week, past its limit of 100 ms.
> - The shelf add rate went from 5.7% last week to 6.5% this week. That meets the goal of 6.0%.

The page load gap is how much slower the page is for people who see the shelf. More people used the shelf, so the test looks like a win. But the page got slower than the team had agreed to accept, so that comes first.

Further down, the report points to a line in the team's log from that week: "Switched the shelf to larger product photos."

The demo also shows what happens with no new data, a broken export, and the model switched off. I wrote the model's replies in the demo by hand. Everything else is the real code.

## Try a different export

What happens if a second team calls the test group B and their visitor column `audience`? I put those choices in a [mapping file](sample/mapping.json). The [adapter](selfcheck/import_week.py) reads a [fictional partner export](sample/export.csv) and hands the normalized rows to the same checks and report calculations. The numbers should match the sample above. This path never starts a model or contacts a service.

From the repository root, run this command twice.

```sh
python3 -m selfcheck.import_week --plan sample/experiment.json --mapping sample/mapping.json --export sample/export.csv --as-of 2026-12-21 --out reports/import
```

The first run writes `reports/import/buy-again-v1/2026-12-20.md`. The second says **Already current**. Change the inputs for that week and the adapter stops before overwriting the report, even if rounding would hide the change. I chose to require a reviewer for corrections because a team may already be acting on the earlier version.

See the [export contract and recovery guide](docs/exports.md) for the setup and failure cases. The [tests](tests/test_import_week.py) exercise a duplicate delivery, two simultaneous imports, malformed rows and an interrupted write. This is a local integration tested on synthetic data. I haven’t deployed it with an outside team.

## When a smaller gap misleads

Suppose the load time gap falls below 100 ms. Did we fix the shelf? Run `python3 guardrails.py` to change one group at a time. Each scenario adjusts the final week of the [same sample](sample/daily.csv) in memory and uses the report’s real [decision rules](selfcheck/facts.py).

| Scenario | Shelf mean | Gap | Original plan | With 1,200 ms budget |
| --- | ---: | ---: | --- | --- |
| Original sample | 1,228 ms | 143 ms | Stop and look | Stop and look |
| Shelf faster | 1,168 ms | 83 ms | On track | On track |
| Control slower | 1,228 ms | 83 ms | On track | Stop and look |

Both changes close the gap by 60 ms. In the last row, the average wait for shoppers with the shelf stays the same. I’d investigate the slowdown in the control group before resuming the rollout.

The last column adds an illustrative ceiling on average load time for visitors with the shelf. It leaves the [original plan](sample/experiment.json) unchanged. For a real test, agree on a budget before launch and check slow devices separately. A visitor-weighted mean can hide long waits on older phones. “On track” only means the configured checks passed.

## How it works

1. **Is there anything to report?** It needs two full weeks, seven new days since the last report, and groups of the planned size. It also stops if a value is impossible, or if a busy column drops to zero, which usually means missing data. It tells you what's wrong.
2. **Do the maths.** Python adds up the week and compares it with the goals and limits the team wrote down.
3. **Decide the verdict.** A crossed limit means "Stop and look", even if everything else went well. A missed goal means "Not there yet". Otherwise it's "On track". The AI has no say in this.
4. **Read the log.** The model picks up to two lines from the team's log that might be connected, and suggests one question for the meeting. Python copies the lines, so they can't be misquoted. Both are labelled as coming from a model.
5. **If the model is off or its reply is unusable,** the report goes out without that part. The numbers are the same either way.

## What went wrong on the way

**The first version checked the AI's sentences.** The model wrote lines like "The page load gap rose to ___" and Python filled in the number. Then a list of banned words caught mistakes, such as "fell" when the number rose. I kept fixing the format until 39 of 40 summaries passed.

Then I had it reviewed. "Improved from 58 ms to 143 ms" passed. So did "dipped to 143 ms". In one live run the model wrote something true, my check rejected it, and the second try was false and passed. I had measured how often the AI passed my rules, not how often it was right.

Python already had the numbers, so it could write the sentences too.

**Then I tested the one job the AI had left.** I made up nine weeks, marked the log line that fits, and ran each one ten times with Qwen4-35B-A3B, shuffling the log each time:

| | Result |
| --- | --- |
| Six weeks where one line fits | Found it 60 times out of 60 |
| Two weeks where no line fits | Picked something anyway, 15 times out of 20 |
| One week with no problem to explain | Correctly picked nothing, 10 out of 10 |

In these examples, the model found the relevant line but often guessed when no line fit. Early on it kept blaming "Free delivery weekend announced to everyone". A shared event alone gives little reason to blame it for the gap unless the groups reacted differently. I added that rule, which fixed most of it. But it still blames a server fault that slowed the app for everyone. So the report warns you, right under the pick.

**A second review broke the data checks.** If an export stayed broken for more than a week, my "suddenly zero" check got used to the zeros and the report said "On track". That's fixed, and it's now one of the tests.

## How I’d test this with a team

I’d give experiment owners different, previously unseen reports to triage, alternating between the table alone and the same format with a log suggestion. Balance difficulty across the two versions. Include longer logs, unrelated incidents and weeks with no useful lead. Have a second reviewer mark plausible next checks before showing anyone the model output.

Measure time to a defensible next check, wrong rollout recommendations and false leads on weeks with no relevant entry. Include cases where a reviewer never finds a useful lead. If the suggestion saves time but sends more people down the wrong path, keep the table and turn suggestions off. I haven’t run this pilot.

## Alternatives I thought about

- **Let the AI do the whole report.** It's less code, but then someone has to check every number and every sentence.
- **Use no AI at all.** That works, and it's what you get when the model is off. A useful suggestion might save reading time on long logs. The pilot would test that.

## What it doesn't do

- **It doesn't tell you if a change is just luck.** It tells you whether you're past a goal or a limit. Use your experiment tool for statistical significance.
- **Nobody checks the question.** Digits and most number words are blocked, and that's all.
- **It can't spot every bad export.** It catches zeros, missing days and days with far too few visitors. A wrong number that looks normal gets through.
- **The nine weeks are made up, with three or four log lines each, and the ten runs are often alike.** A real log is longer and messier. `python3 trials.py` runs the same test on your model.
- **Two tests with nearly the same name can clash.** "Checkout test" and "Checkout: test!" would share a folder.
- **I've run it by hand, not on a schedule yet.**

## Use it on your own test

1. Put your daily numbers in a CSV like [sample/daily.csv](sample/daily.csv), with one row per day for each group. Use counts for things like orders, and the day's average for things like load time.
2. Write your goals and limits in a file like [sample/experiment.json](sample/experiment.json). Do this before you look at the results.
3. If you keep a log, write one line per event, like [sample/team-log.md](sample/team-log.md).
4. Run it:

```sh
python3 -m selfcheck --plan my-test.json --data my-daily.csv --log my-log.md
```

For the AI part, start a local model first. Any server that accepts OpenAI-style requests should work, such as [llama.cpp](https://github.com/ggml-org/llama.cpp). Then tell the report where it is:

```sh
export REPORT_MODEL_URL=http://127.0.0.1:8001/v1
export REPORT_MODEL=your-model-name
```

Reports are saved in `reports/`, in a folder for each test, named after the last day they cover. That's how it knows what it has already reported. Add `--redo` to write the same week again. To see it run on the sample, use `python3 -m selfcheck --sample`.

Each metric in the plan file needs these:

| Field | What to write |
| --- | --- |
| `column` | The column in your CSV |
| `type` | `rate` for a count, shown as a percentage of visitors. `mean` for a daily average |
| `compare` | `goal` to judge the test group alone. `control` to judge the difference between the two groups |
| `guardrail` | `true` if it's a limit you must not cross. `false` if it's a goal you want to reach |
| `limit` | The goal or limit |
| `at_least` | `true` if higher is better. `false` if lower is better |
| `unit`, `decimals` | How to show it |

## What I used

| Part | Choice |
| --- | --- |
| Language | Python, standard library only |
| Model | Qwen4-35B-A3B on a 48 GB MacBook Pro |
| Diagram | [Excaliflow](https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/advanced_llm_apps/excaliflow), editable [source](docs/workflow.excalidraw) |
| Building it | AI coding tools wrote most of the code |

## Where the idea came from

Carl Vellotti's [skill-automation-demo](https://github.com/carlvellotti/skill-automation-demo) runs a weekly experiment report on a schedule. One of its sample reports opens with "On track, but the read is stale", because no new data had arrived. I wanted a version that stops before writing that report. The self-running report that puts broken limits first is Carl's idea. The code and the sample data here are new.

## Where things are

| File | What it does |
| --- | --- |
| [selfcheck/data.py](selfcheck/data.py) | Decides if there's anything to report |
| [selfcheck/facts.py](selfcheck/facts.py) | Maths, verdict and every sentence with a number |
| [selfcheck/reader.py](selfcheck/reader.py) | What the model is asked, and the checks on its reply |
| [guardrails.py](guardrails.py) | Replays two ways to close the same load time gap |
| [trials.py](trials.py) | The nine-week test |
| [tests/](tests/test_report.py) | Run the tests with `python3 -m unittest discover -s tests` |
