# /// script
# requires-python = ">=3.14,<3.15"
# dependencies = ["numpy==2.5.0", "scipy==1.18.0"]
# ///

"""Summarize matched zero-shot predictions and simple baselines without model calls."""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

import numpy as np
from scipy.stats import rankdata, spearmanr

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT / "packages/regression"))
from file_scope import hunk_line_counts


def jsonl(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def indexed(rows, key="instance_id"):
    by_id = {r[key]: r for r in rows}
    if len(by_id) != len(rows):
        raise ValueError(f"Duplicate {key}")
    return by_id


def ranks_and_sizes(records, predictions, success):
    if records.keys() != predictions.keys() or records.keys() != success.keys():
        raise ValueError("Benchmark, prediction and outcome task IDs do not match")
    ids = sorted(success)
    observed = np.array([success[i] for i in ids])
    predicted = np.array([predictions[i]["p_success"] for i in ids])
    if not all(np.all((0 <= x) & (x <= 1)) for x in (observed, predicted)):
        raise ValueError("Invalid success probability")
    counts = np.array([hunk_line_counts(records[i]["patch"].split("\n")) for i in ids])
    additions = counts[:, 0]
    changed = counts.sum(axis=1)
    test_size = np.array([len(records[i]["test_patch"]) for i in ids])
    targets = np.column_stack((rankdata(1 - observed), rankdata(1 - predicted)))

    def partial(*controls):
        design = np.column_stack([np.ones(len(ids))] + [rankdata(x) for x in controls])
        residuals = targets - design @ np.linalg.lstsq(design, targets, rcond=None)[0]
        return float(np.corrcoef(residuals.T)[0, 1])

    return {
        "tasks": len(ids),
        "judge_rho": float(spearmanr(1 - observed, 1 - predicted).statistic),
        "additions_rho": float(spearmanr(additions, 1 - observed).statistic),
        "test_patch_characters_rho": float(spearmanr(test_size, 1 - observed).statistic),
        "judge_partial_rho_changed_lines": partial(changed),
        "judge_partial_rho_changed_lines_and_test_size": partial(changed, test_size),
        "judge_mae": float(np.mean(abs(observed - predicted))),
    }


def compare(pro_path, verified_path, private_workspace):
    # Public-only replay uses the two aggregate development-label statistics.
    verified_median = 23 / 26
    verified_mean = json.loads((DATA / "results/published-summary.json").read_text())["judge"]["verified"]["mean_observed"]
    results = {}
    if private_workspace is not None:
        folder = private_workspace / "experiments/regression/results/verified-boolean-outcomes-2026-11-09/verified"
        with (folder / "oof_predictions.csv").open() as stream:
            oof = indexed(list(csv.DictReader(stream)), "task_id")
        predictions = indexed(jsonl(private_workspace / "localdataset/results/judge/opus47_showtests_run.jsonl"))
        success = {i: 1 - float(r["complexity"]) for i, r in oof.items()}
        results["verified"] = ranks_and_sizes(indexed(jsonl(verified_path)), predictions, success)
        actual = [float(r["complexity"]) for r in oof.values()]
        xgb = [float(r["xgboost"]) for r in oof.values()]
        results["verified"]["pooled_xgboost_oof_rho"] = float(spearmanr(actual, xgb).statistic)
        results["verified"]["pooled_xgboost_oof_mae"] = float(np.mean(np.abs(np.subtract(xgb, actual))))
        if not np.allclose([np.median(list(success.values())), np.mean(list(success.values()))],
                           [verified_median, verified_mean], atol=1e-12, rtol=0):
            raise ValueError("Verified OOF targets disagree with the public aggregate constants")

    records = indexed(jsonl(pro_path))
    pred = indexed(jsonl(DATA / "results/judge/pro-zero-shot.jsonl"))
    truth = {i: r["n_resolved"] / r["n_valid"] for i, r in
             indexed(json.loads((DATA / "targets/pro.json").read_text())).items()}
    pro = ranks_and_sizes(records, pred, truth)
    ids = sorted(truth)
    actual = np.array([truth[i] for i in ids])
    constants = {"fixed_half": 0.5, "verified_mean": verified_mean,
                 "verified_median": verified_median, "pro_median": float(np.median(actual))}
    pro["constants"] = {
        name: {"p_success": value, "mae": float(np.mean(abs(actual - value))),
               "mse": float(np.mean((actual - value) ** 2))}
        for name, value in constants.items()
    }
    loo = np.array([np.median(np.delete(actual, i)) for i in range(len(ids))])
    pro["leave_one_out_pro_median_mae"] = float(np.mean(abs(actual - loo)))
    pro["leave_one_out_medians_equal_full_median"] = bool(np.all(loo == constants["pro_median"]))

    # Subtract repository means of *global* ranks, without re-ranking within repos.
    ranks = np.column_stack((rankdata(1 - actual), rankdata([1 - pred[i]["p_success"] for i in ids])))
    repos = np.array([records[i]["repo"] for i in ids])
    for name in np.unique(repos):
        mask = repos == name
        ranks[mask] -= ranks[mask].mean(axis=0)
    pro["repo_centered_rank_correlation"] = float(np.corrcoef(ranks.T)[0, 1])
    pro["ids_with_40_hex_hash"] = sum(bool(re.search(r"(?<![0-9a-f])[0-9a-f]{40}(?![0-9a-f])", i)) for i in ids)
    pro["repo_name_in_budgeted_patches"] = sum(
        any(row["repo"].casefold() in patch.casefold()
            for patch in (row["patch"][:12000], row["test_patch"][:10000]))
        for row in records.values()
    )
    pro["distinct_statement_prefixes"] = len({
        " ".join(records[i]["problem_statement"].strip()[:6000].casefold().split()) for i in ids
    })
    results["pro"] = pro
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pro-records", required=True, type=Path, help="Original Pro v1 test records (JSONL)")
    parser.add_argument("--verified-records", type=Path, help="Verified test records (JSONL)")
    parser.add_argument("--private-workspace", type=Path, help="Workspace prepared with authorized Verified data")
    args = parser.parse_args()
    if bool(args.verified_records) != bool(args.private_workspace):
        parser.error("Pass --verified-records and --private-workspace together")
    print(json.dumps(compare(args.pro_records, args.verified_records, args.private_workspace),
                     indent=2, allow_nan=False))
