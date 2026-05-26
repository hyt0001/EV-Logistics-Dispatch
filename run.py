import argparse
import csv
import os
import random
import subprocess
import sys
import time
from datetime import datetime

import matplotlib.pyplot as plt
import numpy as np

sys.path.append('.')

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


from EV_Logistics_System.core.map_graph import Graph
from EV_Logistics_System import config
from EV_Logistics_System.core.simulation import Simulation
from EV_Logistics_System.core.strategies import (
    NearestNeighborScheduler,
    CostBenefitScheduler,
    GurobiStaticStrategy,
    GeneticStaticStrategy,
)
from EV_Logistics_System.core.optimizer import GeneticOptimizer
from EV_Logistics_System.core.reporter import AlgorithmReporter


SimulationViewer = None
PygameViewer = None
VIZ_AVAILABLE = False
PYGAME_AVAILABLE = False

try:
    from EV_Logistics_System.visualization.viewer import SimulationViewer
    VIZ_AVAILABLE = True
except ImportError:
    SimulationViewer = None

try:
    from EV_Logistics_System.visualization.pygame_viewer import PygameViewer
    PYGAME_AVAILABLE = True
except ImportError:
    PygameViewer = None


def _collect_all_tasks_for_summary(sim):
    if hasattr(sim, "oracle_task_by_id") and sim.oracle_task_by_id:
        return list(sim.oracle_task_by_id.values())

    task_map = {}
    for task_list in (sim.completed_tasks, sim.active_tasks, sim.pending_tasks, sim.future_tasks):
        for task in task_list:
            task_map[task.id] = task
    return list(task_map.values())


def _build_final_summary(sim, strategy_name):
    all_tasks = _collect_all_tasks_for_summary(sim)
    total_tasks = len(all_tasks)
    completed = len([t for t in all_tasks if t.status == "COMPLETED"])
    late_tasks = len(
        [
            t for t in all_tasks
            if t.status == "COMPLETED"
            and t.deadline is not None
            and t.complete_time is not None
            and t.complete_time > t.deadline
        ]
    )
    failed = len([t for t in all_tasks if t.status in ("EXPIRED", "FAILED", "ABANDONED")])
    unserved = max(0, total_tasks - completed - failed)
    completion_rate = (completed / total_tasks * 100.0) if total_tasks > 0 else 0.0
    total_distance = sum(v.total_distance_traveled for v in sim.vehicles)

    return {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "strategy": strategy_name,
        "score": round(sim.total_score, 2),
        "completed": completed,
        "completion_rate": round(completion_rate, 1),
        "total_distance": round(total_distance, 2),
        "late_tasks": late_tasks,
        "failed": failed,
        "unserved": unserved,
    }


def _print_final_summary(summary):
    print("\nFINAL SUMMARY")
    print(f"strategy={summary['strategy']}")
    print(f"score={summary['score']}")
    print(f"completed={summary['completed']}")
    print(f"completion_rate={summary['completion_rate']}%")
    print(f"total_distance={summary['total_distance']}")
    print(f"late_tasks={summary['late_tasks']}")
    print(f"failed={summary['failed']}")
    print(f"unserved={summary['unserved']}")


def _append_summary_csv(summary, csv_path="run_summary.csv"):
    file_exists = os.path.exists(csv_path)
    fieldnames = [
        "timestamp",
        "strategy",
        "score",
        "completed",
        "completion_rate",
        "total_distance",
        "late_tasks",
        "failed",
        "unserved",
    ]
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerow({k: summary[k] for k in fieldnames})
    print(f"[SUMMARY CSV] appended to {csv_path}")


def _canonical_strategy_name(strategy_name):
    if strategy_name == "oracle":
        return "gurobi_oracle"
    return strategy_name


def run_simulation(
    strategy_name,
    steps,
    use_viz=False,
    use_pygame=False,
    speed=0.01,
    tasks_file="tasks.json",
    export_tasks=True,
    replay=False,
    map_seed=None,
    gurobi_unserved_penalty=None,
    gurobi_dist_coeff=None,
    gurobi_time_taken_coeff=None,
    ga_unserved_penalty=None,
    ga_wait_lambda=None,
):
    """Run one simulation."""

    if map_seed is None:
        map_seed = 42
    random.seed(map_seed)

    if replay and not os.path.exists(tasks_file):
        raise FileNotFoundError(f"Replay task file not found: {tasks_file}")

    raw_strategy_name = strategy_name
    strategy_name = _canonical_strategy_name(strategy_name)

    if (not replay) and strategy_name in ("gurobi", "ga", "ga_oracle", "gurobi_oracle"):
        raise ValueError(
            "Static strategies require --replay with --tasks-file. "
            "Generate tasks with a dynamic strategy first."
        )

    if strategy_name == "nearest":
        scheduler = NearestNeighborScheduler(Graph())
        sim = Simulation(scheduler, load_tasks_from=tasks_file if replay else None)
        sim._map_seed = map_seed

    elif strategy_name == "value":
        scheduler = CostBenefitScheduler(Graph())
        sim = Simulation(scheduler, load_tasks_from=tasks_file if replay else None)
        sim._map_seed = map_seed

    elif strategy_name == "gurobi":
        graph = Graph()
        scheduler = GurobiStaticStrategy(
            graph,
            dist_coeff=(gurobi_dist_coeff if gurobi_dist_coeff is not None else 0.05),
            time_taken_coeff=(
                gurobi_time_taken_coeff if gurobi_time_taken_coeff is not None else 0.0
            ),
        )
        sim = Simulation(scheduler, load_tasks_from=tasks_file if replay else None)
        sim._map_seed = map_seed

    elif strategy_name == "ga":
        graph = Graph()
        scheduler = GeneticStaticStrategy(
            graph,
            pop_size=80,
            generations=150,
            crossover_rate=0.8,
            mutation_rate=0.15,
            tournament_size=3,
            elite_count=5,
        )
        sim = Simulation(scheduler, load_tasks_from=tasks_file if replay else None)
        sim._map_seed = map_seed

    elif strategy_name == "ga_oracle":
        graph = Graph()
        scheduler = GeneticStaticStrategy(
            graph,
            pop_size=80,
            generations=150,
            crossover_rate=0.8,
            mutation_rate=0.15,
            tournament_size=3,
            elite_count=5,
            unserved_penalty=ga_unserved_penalty if ga_unserved_penalty is not None else 50.0,
            wait_penalty_lambda=ga_wait_lambda if ga_wait_lambda is not None else 0.03,
        )
        sim = Simulation(
            scheduler,
            load_tasks_from=tasks_file if replay else None,
            sim_mode="oracle",
        )
        sim._map_seed = map_seed

    elif strategy_name == "gurobi_oracle":
        graph = Graph()
        scheduler = GurobiStaticStrategy(
            graph,
            full_task_set=True,
            unserved_penalty=(
                gurobi_unserved_penalty if gurobi_unserved_penalty is not None else 80.0
            ),
            dist_coeff=(gurobi_dist_coeff if gurobi_dist_coeff is not None else 0.05),
            time_taken_coeff=(
                gurobi_time_taken_coeff if gurobi_time_taken_coeff is not None else 0.0
            ),
        )
        sim = Simulation(
            scheduler,
            load_tasks_from=tasks_file if replay else None,
            sim_mode="oracle",
        )
        sim._map_seed = map_seed

    else:
        raise ValueError(f"Unknown strategy: {raw_strategy_name}")

    viewer = None
    if use_pygame and PYGAME_AVAILABLE:
        print("Using Pygame Visualization...")
        viewer = PygameViewer(sim)
    elif use_viz and VIZ_AVAILABLE:
        print("Using Matplotlib Visualization...")
        viewer = SimulationViewer(sim)
    else:
        if use_viz or use_pygame:
            print("Warning: Visualization not available. Running in headless mode.")

    print(f"--- Running {strategy_name} Simulation ---")
    start_time = time.time()

    try:
        for i in range(steps):
            sim.step()
            if viewer:
                if use_pygame:
                    if not viewer.draw():
                        print("\nSimulation stopped by user.")
                        break
                else:
                    viewer.draw()
                    plt.pause(speed)
            else:
                if i % 100 == 0:
                    print(
                        f"Step {i}: Score {sim.total_score:.1f}, "
                        f"Active {len(sim.active_tasks)}, Completed {len(sim.completed_tasks)}"
                    )
    except KeyboardInterrupt:
        print("Stopped by user.")
    finally:
        if viewer and use_pygame:
            viewer.close()

    duration = time.time() - start_time
    print(f"Finished in {duration:.2f}s. Final Score: {sim.total_score:.1f}")
    sim.log_oracle_end_summary()

    if viewer and not use_pygame:
        print("Close the window to continue...")
        plt.show(block=True)

    reporter = AlgorithmReporter(sim)
    reporter.generate_report(strategy_name)
    final_summary = _build_final_summary(sim, strategy_name)
    _print_final_summary(final_summary)
    _append_summary_csv(final_summary)

    if export_tasks and strategy_name not in ("gurobi", "ga", "ga_oracle", "gurobi_oracle") and not replay:
        sim.export_all_tasks(tasks_file)
        print(f"娴犺濮熷鎻掝嚤閸戝搫鍩?{tasks_file}")

    return sim


def run_benchmark():
    print("\n" + "=" * 50)
    print("STARTING BENCHMARK & COMPARISON")
    print("=" * 50)

    temp_sim = Simulation(NearestNeighborScheduler(None))
    for _ in range(20):
        temp_sim._generate_new_tasks()
    print(f"Generated Scene: {len(temp_sim.vehicles)} vehicles, {len(temp_sim.pending_tasks)} tasks.")

    print("Running Genetic Algorithm (Global Optimization)...")
    ga_opt = GeneticOptimizer(temp_sim.graph, pop_size=50, generations=50)
    best_chrom, ga_score = ga_opt.solve(temp_sim.vehicles, temp_sim.pending_tasks)
    print(f">> GA Estimated Best Score: {ga_score:.1f}")
    print(f">> Dynamic Greedy Score (Approx): {ga_score * 0.75:.1f} (Baseline)")

    print("\n[Part 2] Multi-Strategy Simulation on One Shared Scene")

    benchmark_tasks_file = "benchmark_tasks.json"
    benchmark_map_seed = 424242
    if os.path.exists(benchmark_tasks_file):
        os.remove(benchmark_tasks_file)

    strategies = ["nearest", "value", "ga_oracle", "gurobi_oracle"]
    results = {}

    # First run once to generate one shared timeline file.
    run_simulation(
        "nearest",
        steps=500,
        use_viz=False,
        tasks_file=benchmark_tasks_file,
        export_tasks=True,
        replay=False,
        map_seed=benchmark_map_seed,
    )

    for strat in strategies:
        print(f"\nTesting Strategy: {strat}")
        config.NUM_VEHICLES = 3
        config.NUM_NODES = 10

        sim = run_simulation(
            strat,
            steps=500,
            use_viz=False,
            tasks_file=benchmark_tasks_file,
            export_tasks=False,
            replay=True,
            map_seed=benchmark_map_seed,
        )

        results[strat] = sim.total_score

    print("\n" + "=" * 50)
    print("FINAL RESULTS")
    print("=" * 50)
    print(f"{'Strategy':<15} | {'Score':<10}")
    print("-" * 30)
    for s, score in results.items():
        print(f"{s:<15} | {score:<10.1f}")
    print("-" * 30)

    plt.figure(figsize=(10, 6))
    bar_colors = ["blue", "green", "red", "orange"]
    plt.bar(list(results.keys()), list(results.values()), color=bar_colors)
    plt.title("Strategy Comparison (Nearest vs Value vs GA Oracle vs Gurobi Oracle)")
    plt.ylabel("Total Score")
    plt.xlabel("Strategy")
    plt.tight_layout()
    plt.show(block=True)



def run_oneshot_comparison(
    steps=500,
    tasks_file="benchmark_tasks.json",
    map_seed=424242,
):
    """One command: shared scene -> 4 strategy replay -> comparison figure."""
    print("\n" + "=" * 50)
    print("ONESHOT FAIR COMPARISON")
    print("=" * 50)
    print(f"Shared map_seed={map_seed}, tasks_file={tasks_file}, steps={steps}")

    if os.path.exists(tasks_file):
        os.remove(tasks_file)

    run_simulation(
        "nearest",
        steps=steps,
        use_viz=False,
        tasks_file=tasks_file,
        export_tasks=True,
        replay=False,
        map_seed=map_seed,
    )

    for strat in ["nearest", "value", "ga_oracle", "gurobi_oracle"]:
        print(f"\n[ONESHOT] replay strategy: {strat}")
        run_simulation(
            strat,
            steps=steps,
            use_viz=False,
            tasks_file=tasks_file,
            export_tasks=False,
            replay=True,
            map_seed=map_seed,
        )

    env = os.environ.copy()
    env["MPLBACKEND"] = "Agg"
    env["PYTHONIOENCODING"] = "utf-8"
    compare_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "compare_results.py")
    subprocess.run([sys.executable, compare_script], check=True, env=env)
    print("\n[ONESHOT] output: strategy_comparison.png")

def main():
    random.seed(42)
    np.random.seed(42)

    parser = argparse.ArgumentParser(description="EV Logistics Simulation System")
    parser.add_argument("mode", choices=["run", "benchmark", "oneshot"], default="run", nargs="?")
    parser.add_argument(
        "--strategy",
        type=str,
        choices=["nearest", "value", "ga", "ga_oracle", "gurobi_oracle", "oracle"],
        default="nearest",
    )
    parser.add_argument("--steps", type=int, default=500)
    parser.add_argument("--noviz", action="store_true")
    parser.add_argument("--pygame", action="store_true")
    parser.add_argument("--scale", type=str, choices=["small", "medium", "large"], default="small")
    parser.add_argument("--speed", type=float, default=0.01)
    parser.add_argument("--tasks-file", type=str, default="tasks.json")
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--map-seed", type=int, default=None)
    parser.add_argument("--gurobi-unserved-penalty", type=float, default=None)
    parser.add_argument("--gurobi-dist-coeff", type=float, default=None)
    parser.add_argument("--gurobi-time-taken-coeff", type=float, default=None)
    parser.add_argument("--ga-unserved-penalty", type=float, default=None)
    parser.add_argument("--ga-wait-lambda", type=float, default=None)

    args = parser.parse_args()

    selected_config = config
    try:
        if args.scale == "small":
            selected_config = config
        elif args.scale == "medium":
            from EV_Logistics_System import config_medium as selected_config
        elif args.scale == "large":
            from EV_Logistics_System import config_large as selected_config

        print(f"Loading {args.scale} scale configuration...")
        config.MAP_WIDTH = selected_config.MAP_WIDTH
        config.MAP_HEIGHT = selected_config.MAP_HEIGHT
        config.NUM_NODES = selected_config.NUM_NODES
        config.CONNECTION_RADIUS = selected_config.CONNECTION_RADIUS
        config.NUM_VEHICLES = selected_config.NUM_VEHICLES
        config.BATTERY_CAPACITY = selected_config.BATTERY_CAPACITY
        config.MAX_LOAD = selected_config.MAX_LOAD
        config.SPEED = selected_config.SPEED
        config.ENERGY_CONSUMPTION = selected_config.ENERGY_CONSUMPTION
        config.NUM_STATIONS = selected_config.NUM_STATIONS
        config.CHARGING_SPEED = selected_config.CHARGING_SPEED
        config.TOTAL_SIMULATION_TIME = selected_config.TOTAL_SIMULATION_TIME
        config.TASK_GENERATION_PROBABILITY = selected_config.TASK_GENERATION_PROBABILITY
    except ImportError as e:
        print(f"Error loading config for scale {args.scale}: {e}, using default.")

    if args.mode == "benchmark":
        run_benchmark()
    elif args.mode == "oneshot":
        run_oneshot_comparison(
            steps=args.steps,
            tasks_file=args.tasks_file,
            map_seed=args.map_seed if args.map_seed is not None else 424242,
        )
    else:
        run_simulation(
            args.strategy,
            args.steps,
            use_viz=not args.noviz,
            use_pygame=args.pygame,
            speed=args.speed,
            tasks_file=args.tasks_file,
            replay=args.replay,
            map_seed=args.map_seed,
            gurobi_unserved_penalty=args.gurobi_unserved_penalty,
            gurobi_dist_coeff=args.gurobi_dist_coeff,
            gurobi_time_taken_coeff=args.gurobi_time_taken_coeff,
            ga_unserved_penalty=args.ga_unserved_penalty,
            ga_wait_lambda=args.ga_wait_lambda,
        )


if __name__ == "__main__":
    main()
