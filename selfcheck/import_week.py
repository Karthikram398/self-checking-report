"""Read one complete two-week UTC export into a local, no-model report."""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import tempfile
from datetime import date, timedelta
from pathlib import Path

from .data import Stop, check_ready, load_plan, parse_days, read_text
from .facts import build_facts
from .report import render


def distinct_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise Stop("Duplicate keys in the mapping. Keep one value per key.")
    return result


def mapping(path, plan):
    cfg = json.loads(read_text(path, "mapping"), object_pairs_hook=distinct_fields)
    if not isinstance(cfg, dict) or set(cfg) != {"experiment_id", "columns", "groups"}:
        raise Stop("Supply experiment_id, columns and groups in the mapping.")
    key, columns, groups = cfg["experiment_id"], cfg["columns"], cfg["groups"]
    if not isinstance(key, str) or not re.fullmatch("[a-z0-9][a-z0-9-]{0,63}", key):
        raise Stop("Use a stable lowercase experiment ID with letters, digits and hyphens.")
    for field in (columns, groups):
        if not isinstance(field, dict) or not all(
            isinstance(v, str) and v.strip() == v and v.isprintable() and v
            for v in (*field.keys(), *field.values())
        ) or len(set(field.values())) != len(field):
            raise Stop("Use unique nonempty labels in each mapping.")
    metrics = {m["column"] for m in plan["metrics"]}
    if metrics & {"date", "group"} or set(columns) != {"date", "group", "visitors", *metrics}:
        raise Stop("Map exactly date, group, visitors and every metric column in the plan.")
    if set(groups.values()) != {plan["control_group"], plan["test_group"]}:
        raise Stop("Map exactly two source labels to the planned groups.")
    return cfg


def normalize(source, plan, cfg):
    columns, groups = cfg["columns"], cfg["groups"]
    counts = {"visitors"} | {m["column"] for m in plan["metrics"] if m["type"] == "rate"}
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=columns)
    writer.writeheader()
    with Path(source).open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        header = next(reader, [])
        if len(header) != len(columns) or set(header) != set(columns.values()):
            raise Stop("Export headers changed. Check missing, duplicated or extra columns.")
        for index, values in enumerate(reader, 1):
            if index > 28 or len(values) != len(header):
                raise Stop(f"Check export row {index}. Expected 28 complete rows.")
            fields = dict(zip(header, values))
            row = {target: fields[src] for target, src in columns.items()}
            if row["group"] not in groups:
                raise Stop(f"Unknown group on row {index}. Check the mapping.")
            row["group"] = groups[row["group"]]
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", row["date"]):
                raise Stop(f"Use YYYY-MM-DD for the UTC day on row {index}.")
            for name, value in row.items():
                if name in ("date", "group"):
                    continue
                pattern = r"[0-9]{1,12}" if name in counts else r"[0-9]{1,12}(?:\.[0-9]{1,9})?"
                if not re.fullmatch(pattern, value):
                    raise Stop(f"Invalid {name} on row {index}. Check units and number format.")
            writer.writerow(row)
    stream.seek(0)
    return parse_days(stream, plan)


def publish(path, payload):
    """Only expose a complete file. Concurrent writers cannot replace the winner."""
    if path.parent.is_symlink() or path.parent.parent.is_symlink():
        raise Stop("Choose a private output directory without symlinks.")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stage:
        staged = Path(stage.name)
        try:
            stage.write(payload)
            stage.flush()
            os.fsync(stage.fileno())
            stage.close()
            try:
                os.link(staged, path)
            except FileExistsError:
                if path.is_symlink() or not path.is_file() or path.read_bytes() != payload:
                    raise Stop("Existing report differs. Reconcile the inputs and use a new output folder for a reviewed revision.")
                return False
            return True
        finally:
            staged.unlink(missing_ok=True)


def import_week(plan_path, mapping_path, source, out, today):
    plan = load_plan(plan_path)
    cfg = mapping(mapping_path, plan)
    rows = normalize(source, plan, cfg)
    last = check_ready(rows, plan, today, None)
    if last != today - timedelta(days=1):
        raise Stop("Expected two complete UTC weeks ending yesterday. Check the export cutoff.")
    # Reordering rows or columns does not change the identity of the input.
    canonical = [(d.isoformat(), g, vals) for (d, g), vals in sorted(rows.items())]
    digest = hashlib.sha256(json.dumps([plan, cfg, canonical], sort_keys=True).encode()).hexdigest()
    report = render(plan, build_facts(rows, plan, last), last, None, [])
    report += f"\nExperiment ID: {cfg['experiment_id']} · UTC through {last} · Input SHA-256: {digest}\n"
    path = Path(out) / cfg["experiment_id"] / f"{last}.md"
    return path, publish(path, report.encode())


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--plan", required=True)
    cli.add_argument("--mapping", required=True)
    cli.add_argument("--export", required=True)
    cli.add_argument("--out", required=True)
    cli.add_argument("--as-of", required=True, type=date.fromisoformat,
                     help="UTC date immediately after the last complete day, YYYY-MM-DD")
    args = cli.parse_args()
    try:
        path, created = import_week(args.plan, args.mapping, args.export, args.out, args.as_of)
    except Stop as exc:
        cli.error(str(exc))
    except (ValueError, OSError, OverflowError, csv.Error):
        cli.error("Check the UTF-8 input files, date, folder permissions and hard-link support.")
    print("Created" if created else "Already current", path)


if __name__ == "__main__":
    main()
