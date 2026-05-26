"""
Compare strategy reports and render a summary chart.

Default main strategy set:
- nearest
- value
- ga_oracle
- gurobi_oracle
"""

from __future__ import annotations

import json
import os
from typing import Dict

import matplotlib.pyplot as plt


STRATEGIES = ["nearest", "value", "ga_oracle", "gurobi_oracle"]
LABELS = {
    "nearest": "Nearest\n(Dynamic)",
    "value": "Value\n(Dynamic)",
    "ga_oracle": "GA Oracle\n(Static Heuristic)",
    "gurobi_oracle": "Gurobi Oracle\n(Static Optimal)",
}
COLORS = {
    "nearest": "#4C72B0",
    "value": "#55A868",
    "ga_oracle": "#FF7F0E",
    "gurobi_oracle": "#C44E52",
}


def load_results() -> Dict[str, dict]:
    results: Dict[str, dict] = {}
    missing = []

    for s in STRATEGIES:
        path = f"{s}_report.json"
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                results[s] = json.load(f)
            print(f"[OK] loaded {path}")
        else:
            missing.append(path)
            print(f"[MISS] {path}")

    if not results:
        raise SystemExit("No report json files found. Run strategies first.")

    if missing:
        print("\nMissing files (partial comparison will continue):")
        for m in missing:
            print(f"  - {m}")

    return results


def print_table(results: Dict[str, dict]) -> None:
    ordered = [s for s in STRATEGIES if s in results]
    print("\n=== Strategy Summary ===")
    print(
        "strategy, score, completion_rate, completed, "
        "late_deliveries, total_distance, failed_or_unserved"
    )
    for s in ordered:
        r = results[s]
        failed_or_unserved = r.get(
            "failed_or_unserved",
            max(0, r.get("total_tasks_generated", 0) - r.get("tasks_completed", 0)),
        )
        print(
            f"{s}, "
            f"{r.get('total_score', 0)}, "
            f"{r.get('task_completion_rate', 0)}%, "
            f"{r.get('tasks_completed', 0)}, "
            f"{r.get('late_deliveries', 0)}, "
            f"{r.get('total_distance', 0)}, "
            f"{failed_or_unserved}"
        )


def plot(results: Dict[str, dict]) -> None:
    ordered = [s for s in STRATEGIES if s in results]
    labels = [LABELS[s] for s in ordered]

    fig, axes = plt.subplots(1, 4, figsize=(20, 5))
    fig.suptitle("EV Fleet Dispatch: Main Strategy Comparison")

    score_vals = [results[s].get("total_score", 0) for s in ordered]
    rate_vals = [results[s].get("task_completion_rate", 0) for s in ordered]
    dist_vals = [results[s].get("total_distance", 0) for s in ordered]
    fail_unserved_vals = []
    for s in ordered:
        r = results[s]
        if "failed_or_unserved" in r:
            fail_unserved_vals.append(r.get("failed_or_unserved", 0))
            continue
        if "failed" in r or "unserved" in r:
            fail_unserved_vals.append(r.get("failed", 0) + r.get("unserved", 0))
            continue
        # Fallback for reporter json: unresolved tasks = total - completed
        fail_unserved_vals.append(
            max(0, r.get("total_tasks_generated", 0) - r.get("tasks_completed", 0))
        )
    bar_colors = [COLORS[s] for s in ordered]

    axes[0].bar(labels, score_vals, color=bar_colors)
    axes[0].set_title("Total Score")
    axes[0].tick_params(axis="x", labelsize=8)

    axes[1].bar(labels, rate_vals, color=bar_colors)
    axes[1].set_title("Completion Rate (%)")
    axes[1].set_ylim(0, 110)
    axes[1].tick_params(axis="x", labelsize=8)

    axes[2].bar(labels, dist_vals, color=bar_colors)
    axes[2].set_title("Total Distance")
    axes[2].tick_params(axis="x", labelsize=8)

    axes[3].bar(labels, fail_unserved_vals, color=bar_colors)
    axes[3].set_title("Failed/Unserved")
    axes[3].tick_params(axis="x", labelsize=8)

    plt.tight_layout()
    out = "strategy_comparison.png"
    plt.savefig(out, dpi=150)
    print(f"\nSaved chart to {out}")
    plt.show()


def main() -> None:
    print("Main strategy set:", ", ".join(STRATEGIES))
    results = load_results()
    print_table(results)
    plot(results)


if __name__ == "__main__":
    main()
