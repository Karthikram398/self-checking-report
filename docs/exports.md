# Connect a weekly export

The adapter accepts two complete weeks of **daily aggregate rows**. Give the experiment owner a read-only export role. Put their CSV, your reviewed JSON files and the reports in a private local directory outside the checkout. Use a directory you control on a filesystem that supports hard links.

## Before connecting another team

Ask the owner what each group represents, where the day ends, what the denominator counts and which thresholds would block expansion. Check one day from each group against the source dashboard. Swapping group labels or exporting seconds instead of milliseconds can reverse a decision without breaking the schema.

- Copy [the plan](../sample/experiment.json) and [mapping](../sample/mapping.json). Use a distinct `experiment_id` per experiment, up to 64 lowercase letters, digits or hyphens starting with a letter or digit. Keep that ID for reruns.
- Map canonical field names to exact CSV headers. Map source group labels to the control and test labels in the plan. Extra, missing or duplicate headers stop the import. Label matching is case sensitive.
- Export one row per UTC day and group as comma-separated UTF-8 text. For `--as-of 2026-12-21`, send 7–20 December inclusive. Exclude the current day. Convert to UTC upstream before aggregation. Choose the same weekday each cycle. The caller controls cadence and the as-of date, so a historical run checks freshness against that date.
- Use plain nonnegative whole numbers for visitors and rate numerators. A rate counts visitors who took an action, not total events. Numerators cannot exceed visitors. Daily means use visitor weights. Use a dot for decimals, up to nine fractional digits and twelve integer digits. Keep each metric in the units agreed in the plan.
- Use trusted configuration files. The plan supplies labels printed in Markdown. Exclude personal identifiers and free text from the CSV. The adapter runs locally with no team-log suggestions.

## If a run stops

| Symptom | What to do |
| --- | --- |
| Missing day, changed header or inconsistent split | Compare both groups with the upstream report. Fix the export, then rerun with the same as-of date. Never plug a gap with zeros. |
| Already current | Reuse the existing report. The output folder, experiment ID and week ending identify the file. Reordered rows and columns leave the normalized data unchanged. |
| Existing report differs | Reconcile the data, mapping, plan and software version with the owner. Keep the earlier file. For an approved revision, select a separate private output folder, record why the revision was needed and tell readers which copy supersedes the other. |
| Permissions or write failure | Check space and hard-link support. Retry the same command. The adapter links a complete file into place so two concurrent attempts cannot overwrite each other. A hard process kill may leave a temporary file. Only the dated Markdown file is a completed report. |

The report includes a SHA-256 digest of the normalized rows, plan and mapping for comparison. It does not authenticate the sender or detect bad upstream definitions. The adapter prevents duplicate files at one destination. It does not coordinate multiple output folders, send notifications or manage a schedule.
