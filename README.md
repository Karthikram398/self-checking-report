# Self-Checking Report

A weekly A/B test report that stops when the data looks wrong. Code writes every number. The AI only points to lines in the team's log and suggests a question.

(An A/B test shows two versions of something to two groups of people and compares what they do.)

**In short**

- **The problem:** AI can write a weekly report that reads well. If one number is wrong, or the data is a week old, the team makes a decision on it anyway.
- **What I built:** Python checks the data, does the maths and writes the verdict. A model on my Mac then reads the team's log and points to what might be worth a look.
- **What I learned:** in my first version the AI wrote the summary and my checks passed 39 of 40. A reviewer then wrote 25 misleading sentences, and 24 got through. So I took the summary away from the AI.

![Workflow. Daily numbers come in. If there isn't a full, fresh week, there's no report and it says why. Otherwise Python writes the numbers and the verdict, a local model reads the team log, and the report goes out. If the model is off, the report still goes out.](docs/workflow.png)

## Try it in a second

You need Python 3.10 or newer. There is nothing to install.

```sh
git clone https://github.com/Karthikram398/self-checking-report.git
cd self-checking-report
python3 demo.py
```

The demo is about a made-up grocery app. Half the visitors see a new "Buy Again" shelf and half don't. This is the top of the report:

> **Stop and look.**
>
> - The page load gap went from 58 ms last week to 143 ms this week, past its limit of 100 ms.
> - The shelf add rate went from 5.7% last week to 6.5% this week. That meets the goal of 6.0%.

The page load gap is how much slower the page is for people who see the shelf. More people used the shelf, so the test looks like a win. But the page got slower than the team had agreed to accept, so that comes first.

Further down, the report points to a line in the team's log from that week: "Switched the shelf to larger product photos."

The demo also shows what happens with no new data, a broken export, and the model switched off. I wrote the model's replies in the demo by hand. Everything else is the real code.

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

It's good at finding the right line and bad at saying "nothing here". Early on it kept blaming "Free delivery weekend announced to everyone". News that reached both groups can't explain a difference between them. I added that rule, which fixed most of it. But it still blames a server fault that slowed the app for everyone. So the report warns you, right under the pick.

**A second review broke the data checks.** If an export stayed broken for more than a week, my "suddenly zero" check got used to the zeros and the report said "On track". That's fixed, and it's now one of the tests.

## Alternatives I thought about

- **Let the AI do the whole report.** It's less code, but then someone has to check every number and every sentence.
- **Use no AI at all.** That works, and it's what you get when the model is off. The model saves you from reading the whole log, which matters more when the log is long.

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
| [trials.py](trials.py) | The nine-week test |
| [tests/](tests/test_report.py) | 25 tests. Run them with `python3 -m unittest discover -s tests` |
