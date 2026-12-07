"""Запуск сценариев, агрегирование результатов и экспорт в CSV."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from math import inf, sqrt
import csv
import json
from pathlib import Path
from statistics import fmean, stdev

from model import Config, POLICIES, Simulation, analytic, generate, self_test

SEEDS = range(22000, 22020)
PILOT_SEEDS = range(7100, 7105)
T95 = {5: 2.776445105, 20: 2.093024054}


def design():
    cfg = Config()
    result = {}
    for rate in (60, 120, 180, 240, 270, 300, 360):
        for policy in POLICIES:
            result[f"base_{rate}_{policy}"] = replace(cfg, rate=rate, policy=policy)
    for label, shares in (("equal", (1/3, 1/3, 1/3)), ("skew", (0.90, 0.05, 0.05))):
        for policy in POLICIES:
            result[f"{label}_180_{policy}"] = replace(cfg, policy=policy, shares=shares)
    for rate in (180, 240, 270):
        for q in (0, 2, 8):
            result[f"soft_{rate}_{q}"] = replace(cfg, rate=rate, qsoft=q)
    for rate in (180, 270):
        for policy in POLICIES:
            result[f"fail_{rate}_{policy}"] = replace(cfg, rate=rate, policy=policy, outage=(60, 90))
        for label, batch, cv2 in (("batch", 4, False), ("lognorm", 1, True), ("both", 4, True)):
            result[f"{label}_{rate}"] = replace(cfg, rate=rate, batch=batch, cv2=cv2)
    for period in (0.1, 1.0, 2.0):
        result[f"probe_{period:g}"] = replace(cfg, period=period, outage=(60, 90))
    for rate in (280, 290):
        for policy in ("global", "threshold"):
            result[f"boundary_{rate}_{policy}"] = replace(cfg, rate=rate, policy=policy)
    for period in (0.1, 0.5):
        result[f"final_fail_{period:g}"] = replace(cfg, qsoft=8, period=period, outage=(60, 90))
    result["final_skew_180"] = replace(cfg, qsoft=8, shares=(0.90, 0.05, 0.05))
    result["final_batch_180"] = replace(cfg, qsoft=8, batch=4)
    result["final_lognorm_180"] = replace(cfg, qsoft=8, cv2=True)
    result["long_270"] = replace(cfg, rate=270, horizon=360, warmup=60)
    result["analytic"] = replace(cfg, rate=48, shares=(1, 0, 0), servers=(0,),
                                 qsoft=2, qmax=2, rtt=(0, 0, 0), deadline=inf,
                                 horizon=360, warmup=60)
    for rate in (180, 270):
        for policy in POLICIES:
            result[f"pilot_{rate}_{policy}"] = replace(cfg, rate=rate, policy=policy)
    return result


def replicate(task):
    label, cfg, seed = task
    summary, profile, phases = Simulation(cfg).run(generate(cfg, seed))
    for row in [summary, *profile, *phases]:
        n = row["arrivals"]
        for outcome in ("timeout", "reject", "error", "stale"):
            row[outcome + "_rate"] = row[outcome] / n if n else None
    prefix = {"scenario": label, "seed": seed}
    return {**prefix, **summary}, [{**prefix, **r} for r in profile], [{**prefix, **r} for r in phases]


def write_csv(path, rows):
    if not rows:
        return
    columns = dict.fromkeys(k for row in rows for k in row)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, columns)
        writer.writeheader()
        writer.writerows(rows)


def margins(values):
    if len(values) < 2 or len(values) not in T95:
        return None
    return T95[len(values)] * stdev(values) / sqrt(len(values))


def aggregate(runs, *keys):
    groups = defaultdict(list)
    for row in runs:
        groups[tuple(row[k] for k in keys)].append(row)
    output = []
    for group, rows in groups.items():
        record = {**dict(zip(keys, group)), "runs": len(rows)}
        for key in rows[0]:
            if key in (*keys, "seed"):
                continue
            values = [r[key] for r in rows if r[key] is not None]
            record[key] = fmean(values) if values else None
            record[key + "_ci"] = margins(values)
            if key == "recovery":
                record["recovered_runs"] = len(values)
        output.append(record)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("results"))
    parser.add_argument("--workers", type=int, default=1)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--scenario", choices=design())
    selection.add_argument("--single", action="store_true", help="Один прогон со своими параметрами.")
    selection.add_argument("--check", action="store_true")
    parser.add_argument("--seed", type=int, default=22000)
    parser.add_argument("--rate", type=float, default=180)
    parser.add_argument("--policy", choices=POLICIES, default="threshold")
    parser.add_argument("--qsoft", type=int, default=4)
    parser.add_argument("--outage", action="store_true", help="Отключить A1 с 60 до 90 с.")
    args = parser.parse_args()
    if args.check:
        self_test()
        return
    scenarios = design()
    if args.single:
        scenarios = {"single": Config(rate=args.rate, qsoft=args.qsoft, policy=args.policy,
                                      outage=(60, 90) if args.outage else None)}
    elif args.scenario:
        scenarios = {args.scenario: scenarios[args.scenario]}
    tasks = [(name, cfg, seed) for name, cfg in scenarios.items()
             for seed in ([args.seed] if args.single else PILOT_SEEDS if name.startswith("pilot_") else SEEDS)]
    args.output.mkdir(parents=True, exist_ok=True)
    runs, seconds, phases = [], [], []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, (run, profile, bands) in enumerate(pool.map(replicate, tasks, chunksize=2), 1):
            runs.append(run)
            seconds.extend(profile)
            phases.extend(bands)
            if i == len(tasks) or runs[i-2]["scenario"] != run["scenario"]:
                print(f"{i}/{len(tasks)}: {run['scenario']}", flush=True)
    write_csv(args.output / "runs.csv", runs)
    write_csv(args.output / "summary.csv", aggregate(runs, "scenario"))
    write_csv(args.output / "seconds.csv", seconds)
    write_csv(args.output / "seconds_mean.csv", aggregate(seconds, "scenario", "second"))
    write_csv(args.output / "phases.csv", phases)
    write_csv(args.output / "phases_mean.csv", aggregate(phases, "scenario", "phase"))
    params = {name: asdict(cfg) for name, cfg in scenarios.items()}
    if "analytic" in params:
        params["analytic"]["deadline"] = None
        params["analytic"]["exact"] = analytic()
    (args.output / "scenarios.json").write_text(json.dumps(params, ensure_ascii=False,
                                                                   indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
