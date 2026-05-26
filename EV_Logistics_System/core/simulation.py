import os
import random
import json
from datetime import datetime

from .entities import Task
from .map_graph import Graph
from .scheduler import BaseScheduler
from .. import config
from .strategies import GurobiStaticStrategy, GeneticStaticStrategy, NearestNeighborScheduler


def _is_static_strategy(scheduler):
    return isinstance(scheduler, (GurobiStaticStrategy, GeneticStaticStrategy))


class Simulation:
    def __init__(self, scheduler: BaseScheduler, load_tasks_from=None, sim_mode="default"):
        self.time = 0
        self.graph = Graph()
        self.vehicles = []
        self.stations = []
        self.pending_tasks = []
        self.future_tasks = []
        self.active_tasks = []
        self.completed_tasks = []
        self.replay_mode = bool(load_tasks_from)
        self.sim_mode = sim_mode
        self.oracle_mode = str(sim_mode).lower() == "oracle"
        self.oracle_task_by_id = {}
        self.oracle_planned_task_ids = set()
        self.oracle_unplanned_task_ids = set()
        # Reporting helper: stable denominator for replay experiments.
        self.loaded_task_total = 0

        self.scheduler = scheduler
        self.scheduler.graph = self.graph

        self.total_score = 0
        self.total_delay = 0

        self.run_log_path = self._prepare_run_log()
        self._initialize_world(load_tasks_from)
        self._log_map_snapshot()

        if load_tasks_from:
            self._load_all_tasks(load_tasks_from)
            print(f"[REPLAY] loaded {len(self.future_tasks)} tasks into timeline")
            if self.oracle_mode:
                self._oracle_prepare_tasks_at_t0()
                self._oracle_plan_once_at_t0()

    def _initialize_world(self, load_tasks_from=None):
        if load_tasks_from:
            try:
                with open(load_tasks_from, "r", encoding="utf-8") as f:
                    task_data = json.load(f)
                map_seed = task_data[0].get("_map_seed") if task_data else None
                if map_seed is not None:
                    random.seed(map_seed)
                    self._map_seed = map_seed
                    print(f"[STATIC] replay map seed: {map_seed}")
                else:
                    print("[STATIC] no map seed in task file")
            except Exception as e:
                print(f"[STATIC] failed to read map seed: {e}")

        self.graph.generate_random_map(
            config.NUM_NODES,
            config.MAP_WIDTH,
            config.MAP_HEIGHT,
            config.CONNECTION_RADIUS,
        )

        from .entities import ChargingStation, Vehicle

        station_nodes = random.sample(list(self.graph.nodes.keys()), config.NUM_STATIONS)
        self.stations = []
        for i, node_id in enumerate(station_nodes):
            self.graph.nodes[node_id]["type"] = "station"
            self.stations.append(
                ChargingStation(i, node_id, capacity=2, charging_speed=config.CHARGING_SPEED)
            )

        start_nodes = random.choices(list(self.graph.nodes.keys()), k=config.NUM_VEHICLES)
        for i in range(config.NUM_VEHICLES):
            self.vehicles.append(
                Vehicle(
                    i,
                    start_nodes[i],
                    config.BATTERY_CAPACITY,
                    config.MAX_LOAD,
                    config.SPEED,
                    config.ENERGY_CONSUMPTION,
                )
            )

        print(
            f"[INIT] map: {len(self.graph.nodes)} nodes, {len(list(self.graph.G.edges()))} edges"
        )
        print(f"[INIT] vehicles: {len(self.vehicles)}, stations: {len(self.stations)}")

    def _load_all_tasks(self, task_path):
        with open(task_path, "r", encoding="utf-8") as f:
            task_dicts = json.load(f)

        if not task_dicts:
            return

        min_ct = min(d["create_time"] for d in task_dicts)
        seen_ids = set()
        for td in task_dicts:
            task_id = td["id"]
            if task_id in seen_ids:
                continue
            seen_ids.add(task_id)

            norm_create = td["create_time"] - min_ct
            norm_deadline = td["deadline"] - min_ct if td["deadline"] is not None else None

            # Static planning should target final destination directly.
            delivery_node_id = td.get("final_delivery_node_id") or td["delivery_node_id"]

            task = Task(
                task_id=task_id,
                create_time=norm_create,
                location=td["location"],
                delivery_node_id=delivery_node_id,
                weight=td["weight"],
                deadline=norm_deadline,
                value=td.get("value", 0),
            )
            # Clear transfer metadata in static replay to avoid transfer-chain loops.
            task.final_delivery_node_id = None
            task.original_task_id = td.get("original_task_id")
            task.status = "FUTURE"
            if task.location == task.delivery_node_id:
                continue
            self.future_tasks.append(task)

        self.future_tasks.sort(key=lambda t: t.create_time)
        self.loaded_task_total = len(self.future_tasks)

    def _release_tasks(self):
        if self.oracle_mode:
            return 0
        released = 0
        while self.future_tasks and self.future_tasks[0].create_time <= self.time:
            task = self.future_tasks.pop(0)
            if task.status == "FUTURE":
                task.status = "PENDING"
            self.pending_tasks.append(task)
            released += 1
        return released

    def step(self):
        self.time += 1
        self._release_tasks()

        if _is_static_strategy(self.scheduler) and not self.scheduler.solved and not self.oracle_mode:
            static_pool = self.pending_tasks + self.future_tasks
            self.scheduler.assign_tasks(self.vehicles, static_pool, self.time)
            self._static_init_vehicles()

        old_count = len(self.pending_tasks)
        self._generate_new_tasks()
        if len(self.pending_tasks) > old_count:
            t = self.pending_tasks[-1]
            print(f"[T={self.time}] new task {t.id}: {t.location}->{t.delivery_node_id}")

        self._update_vehicles_movement()

        for station in self.stations:
            station.step()

        idle_vehicles = [v for v in self.vehicles if v.status == "IDLE"]
        if not _is_static_strategy(self.scheduler) and self.pending_tasks and idle_vehicles:
            assignments = self.scheduler.assign_tasks(self.vehicles, self.pending_tasks, self.time)
            if assignments:
                print(
                    f"[T={self.time}] assignments: "
                    f"{[f'V{vid}->T{assignments[vid].id}' for vid in assignments]}"
                )
            self._apply_assignments(assignments)

        idle_vehicles = [v for v in self.vehicles if v.status == "IDLE"]
        for v in idle_vehicles:
            if v.battery < v.max_battery * 0.3:
                min_dist = float("inf")
                target_station = None
                for s in self.stations:
                    dist = self.graph.get_distance(v.loc, s.loc)
                    if dist < min_dist:
                        min_dist = dist
                        target_station = s

                if target_station:
                    if v.loc != target_station.loc:
                        v.status = "MOVING_TO_STATION"
                        path, _ = self.graph.get_shortest_path(v.loc, target_station.loc)
                        v.set_path(path)
                        if v.target_node is not None and v.distance_to_target is None:
                            v.distance_to_target = self.graph.get_distance(v.loc, v.target_node)
                    else:
                        target_station.join_queue(v)

        self._check_expired_tasks()

    def _static_init_vehicles(self):
        if self.oracle_mode:
            self._oracle_apply_plan_to_simulation()
            return

        if not hasattr(self.scheduler, "vehicle_tasks"):
            print("[WARN] scheduler has no vehicle_tasks, skip static init")
            return

        all_timeline_tasks = self.pending_tasks + self.future_tasks
        pending_by_id = {task.id: task for task in all_timeline_tasks}

        all_assigned_task_ids = set()
        for v in self.vehicles:
            resolved_route = []
            for task in self.scheduler.vehicle_tasks.get(v.id, []):
                task_id = getattr(task, "id", None)
                if task_id is None:
                    continue
                canonical_task = pending_by_id.get(task_id, task)
                resolved_route.append(canonical_task)
                all_assigned_task_ids.add(task_id)
            v.route = resolved_route
            v.route_index = -1

        scheduled_count = 0
        for task in self.pending_tasks[:]:
            if task.id in all_assigned_task_ids:
                task.status = "SCHEDULED"
                self.pending_tasks.remove(task)
                scheduled_count += 1
        print(f"[STATIC INIT] moved {scheduled_count} assigned tasks out of pending")

        future_abandoned = 0
        for task in self.future_tasks[:]:
            if task.id in all_assigned_task_ids:
                if task.status == "FUTURE":
                    task.status = "SCHEDULED"
            elif task.status == "FUTURE":
                # In static planning, unselected future tasks should not enter pending/expire.
                task.status = "ABANDONED"
                self.future_tasks.remove(task)
                future_abandoned += 1

        abandoned_count = 0
        for task in self.pending_tasks[:]:
            if task.status == "PENDING":
                task.status = "ABANDONED"
                self.pending_tasks.remove(task)
                abandoned_count += 1
        print(
            f"[STATIC INIT] abandoned {abandoned_count} pending + "
            f"{future_abandoned} future unselected tasks"
        )

        for v in self.vehicles:
            if not v.route:
                v.current_task = None
                v.status = "IDLE"
                print(f"[STATIC INIT] V{v.id}: no planned tasks")
                continue

            v.route_index = 0
            self._start_task(v, v.route[0])

    def _oracle_prepare_tasks_at_t0(self):
        # Oracle: all tasks are known at t=0 and are part of the system immediately.
        for task in self.future_tasks:
            task.status = "PENDING"
        self.pending_tasks.extend(self.future_tasks)
        self.future_tasks = []
        self.oracle_task_by_id = {task.id: task for task in self.pending_tasks}

    def _oracle_plan_once_at_t0(self):
        if not _is_static_strategy(self.scheduler):
            print("[ORACLE INIT] scheduler is not static, skip oracle planning")
            return
        if not hasattr(self.scheduler, "vehicle_tasks"):
            print("[ORACLE INIT] scheduler has no vehicle_tasks, skip oracle planning")
            return
        static_pool = list(self.pending_tasks)
        self.scheduler.assign_tasks(self.vehicles, static_pool, 0)
        self._oracle_apply_plan_to_simulation()

    def _oracle_apply_plan_to_simulation(self):
        all_tasks = list(self.pending_tasks) + list(self.future_tasks)
        pending_by_id = {task.id: task for task in all_tasks}
        self.oracle_task_by_id.update(pending_by_id)

        planned_ids = set()
        per_vehicle_route_lengths = {}
        for v in self.vehicles:
            resolved_route = []
            for task in self.scheduler.vehicle_tasks.get(v.id, []):
                task_id = getattr(task, "id", None)
                if task_id is None:
                    continue
                canonical_task = self.oracle_task_by_id.get(task_id) or pending_by_id.get(task_id) or task
                self.oracle_task_by_id[task_id] = canonical_task
                canonical_task.assigned_vehicle_id = v.id
                resolved_route.append(canonical_task)
                planned_ids.add(task_id)
            v.route = resolved_route
            v.route_index = -1
            per_vehicle_route_lengths[v.id] = len(resolved_route)

        all_ids = set(self.oracle_task_by_id.keys())
        unplanned_ids = all_ids - planned_ids
        self.oracle_planned_task_ids = planned_ids
        self.oracle_unplanned_task_ids = unplanned_ids

        scheduled_count = 0
        for task in self.pending_tasks[:]:
            if task.id in planned_ids:
                task.status = "SCHEDULED"
                self.pending_tasks.remove(task)
                scheduled_count += 1

        print(f"[ORACLE INIT] total_tasks={len(all_ids)}")
        print(f"[ORACLE INIT] planned_task_ids={sorted(planned_ids)}")
        print(f"[ORACLE INIT] unplanned_task_ids={sorted(unplanned_ids)}")
        print(f"[ORACLE INIT] per_vehicle_route_lengths={per_vehicle_route_lengths}")
        print(f"[ORACLE INIT] moved {scheduled_count} planned tasks out of pending")

        route_planned_ids = {
            t.id for v in self.vehicles for t in getattr(v, "route", []) if hasattr(t, "id")
        }
        if route_planned_ids != planned_ids:
            print(
                f"[ORACLE INIT][WARN] route_planned_ids mismatch: "
                f"planned={len(planned_ids)} routes={len(route_planned_ids)}"
            )

        for v in self.vehicles:
            if not v.route:
                v.current_task = None
                v.status = "IDLE"
                continue
            v.route_index = 0
            self._start_task(v, v.route[0])

    def _start_task(self, vehicle, task):
        if task is None or not hasattr(task, "id"):
            vehicle.current_task = None
            vehicle.status = "IDLE"
            return

        if task in self.pending_tasks:
            self.pending_tasks.remove(task)
        if task not in self.active_tasks:
            self.active_tasks.append(task)
        task.status = "IN_PROGRESS"
        vehicle.current_task = task
        vehicle.status = "MOVING_TO_PICKUP"

        path, _ = self.graph.get_shortest_path(vehicle.loc, task.location)
        vehicle.set_path(path)
        vehicle.distance_to_target = None

        if vehicle.target_node is not None:
            vehicle.distance_to_target = self.graph.get_distance(vehicle.loc, vehicle.target_node)
            print(
                f"[STATIC] V{vehicle.id} -> Task {task.id} "
                f"(pickup={task.location}), dist={vehicle.distance_to_target:.2f}"
            )
        else:
            self._handle_arrival(vehicle)

    def _update_vehicles_movement(self):
        for v in self.vehicles:
            if v.status in ["CHARGING", "WAITING"]:
                continue

            # If vehicle reached pickup before create_time, re-check each step until released.
            if (
                v.status == "MOVING_TO_PICKUP"
                and v.target_node is None
                and v.current_task is not None
            ):
                pickup_loc = getattr(v.current_task, "location", None)
                if pickup_loc is not None and v.loc == pickup_loc:
                    if self.time >= v.current_task.create_time:
                        self._handle_arrival(v)
                    elif self.oracle_mode:
                        print(
                            f"[WAIT] V{v.id} task={v.current_task.id} "
                            f"now={self.time} create_time={v.current_task.create_time}"
                        )

            if v.just_arrived:
                v.just_arrived = False
                self._handle_arrival(v)
                if v.target_node is None and v.status == "IDLE":
                    continue

            if (
                v.target_node is not None
                and v.distance_to_target is not None
                and v.distance_to_target <= 0
            ):
                v.distance_to_target = self.graph.get_distance(v.loc, v.target_node)

            if v.target_node is not None:
                if v.distance_to_target is None:
                    v.distance_to_target = self.graph.get_distance(v.loc, v.target_node)

                if v.distance_to_target >= 99000:
                    print(f"[WARN] V{v.id}: unreachable node {v.target_node}, set IDLE")
                    v.status = "IDLE"
                    v.target_node = None
                    v.distance_to_target = None
                    continue

                move_dist = min(v.speed, v.distance_to_target)
                v.distance_to_target -= move_dist
                v.total_distance_traveled += move_dist
                v.consume_energy(move_dist)

                if v.distance_to_target <= 0:
                    v.loc = v.target_node
                    v.arrive_at_destination()
                    self._handle_arrival(v)

    def _handle_arrival(self, vehicle):
        if isinstance(vehicle.current_task, int):
            task_id = vehicle.current_task
            task = next((t for t in self.pending_tasks if t.id == task_id), None)
            if task is None:
                task = next((t for t in self.active_tasks if t.id == task_id), None)
            vehicle.current_task = task

        if vehicle.status == "MOVING_TO_PICKUP":
            task = vehicle.current_task
            pickup_loc = getattr(task, "location", None)
            if pickup_loc is None:
                pickup_loc = getattr(task, "pickup_node_id", None)

            if (
                task
                and pickup_loc is not None
                and vehicle.loc == pickup_loc
                and self.time >= task.create_time
            ):
                vehicle.current_task.pickup_time = self.time
                print(f"[T={self.time}] V{vehicle.id} picked up Task {vehicle.current_task.id}")
                path, dist = self.graph.get_shortest_path(
                    vehicle.loc, vehicle.current_task.delivery_node_id
                )
                print(
                    f"[T={self.time}] V{vehicle.id} -> delivery "
                    f"{vehicle.current_task.delivery_node_id} (dist={dist:.1f})"
                )
                vehicle.status = "MOVING_TO_DELIVERY"
                vehicle.set_path(path)
                vehicle.distance_to_target = None
                if vehicle.target_node is not None:
                    vehicle.distance_to_target = self.graph.get_distance(
                        vehicle.loc, vehicle.target_node
                    )
                vehicle.just_picked = True
        elif vehicle.status == "MOVING_TO_DELIVERY":
            if vehicle.current_task and vehicle.loc == vehicle.current_task.delivery_node_id:
                task = vehicle.current_task

                if task.final_delivery_node_id is not None:
                    # Never transfer a second-leg task again.
                    if isinstance(task.id, str) and task.id.endswith("-Leg2"):
                        task.final_delivery_node_id = None
                        task.complete_time = self.time
                        task.status = "COMPLETED"
                        if task in self.active_tasks:
                            self.active_tasks.remove(task)
                        self.completed_tasks.append(task)
                        self._calculate_score(task)
                        print(
                            f"[T={self.time}] V{vehicle.id} completed Task {task.id}, "
                            f"score={self.total_score:.1f}"
                        )
                        vehicle.current_task = None
                        vehicle.just_picked = False
                        self._chain_next_task(vehicle)
                        return

                    if task.final_delivery_node_id == vehicle.loc:
                        task.final_delivery_node_id = None
                        task.complete_time = self.time
                        task.status = "COMPLETED"
                        if task in self.active_tasks:
                            self.active_tasks.remove(task)
                        self.completed_tasks.append(task)
                        self._calculate_score(task)
                        print(
                            f"[T={self.time}] V{vehicle.id} completed Task {task.id}, "
                            f"score={self.total_score:.1f}"
                        )
                        vehicle.current_task = None
                        vehicle.just_picked = False
                        self._chain_next_task(vehicle)
                        return

                    print(f"[T={self.time}] V{vehicle.id} transfer point {vehicle.loc} for T{task.id}")
                    base_id = task.original_task_id or task.id
                    new_tid = f"{base_id}-Leg2"
                    existing_ids = {
                        t.id for t in (self.pending_tasks + self.active_tasks + self.completed_tasks)
                    }
                    if new_tid in existing_ids:
                        suffix = 2
                        while f"{new_tid}-{suffix}" in existing_ids:
                            suffix += 1
                        new_tid = f"{new_tid}-{suffix}"
                    new_task = Task(
                        new_tid,
                        task.create_time,
                        vehicle.loc,
                        task.final_delivery_node_id,
                        task.weight,
                        deadline=task.deadline,
                        value=task.value,
                    )
                    new_task.original_task_id = base_id
                    new_task.final_delivery_node_id = None
                    self.pending_tasks.append(new_task)
                    self._log_task_creation(new_task)
                    task.status = "TRANSFERRED"
                    if task in self.active_tasks:
                        self.active_tasks.remove(task)
                    self.completed_tasks.append(task)
                else:
                    task.complete_time = self.time
                    task.status = "COMPLETED"
                    if task in self.active_tasks:
                        self.active_tasks.remove(task)
                    self.completed_tasks.append(task)
                    self._calculate_score(task)
                    print(
                        f"[T={self.time}] V{vehicle.id} completed Task {task.id}, "
                        f"score={self.total_score:.1f}"
                    )

                vehicle.current_task = None
                vehicle.just_picked = False
                self._chain_next_task(vehicle)

        elif vehicle.status == "MOVING_TO_STATION":
            station = next((s for s in self.stations if s.loc == vehicle.loc), None)
            if station:
                station.join_queue(vehicle)

    def _chain_next_task(self, vehicle):
        if not _is_static_strategy(self.scheduler):
            vehicle.status = "IDLE"
            return

        if not getattr(vehicle, "route", None):
            vehicle.status = "IDLE"
            return

        vehicle.route_index += 1
        if vehicle.route_index >= len(vehicle.route):
            vehicle.current_task = None
            vehicle.status = "IDLE"
            print(f"[STATIC] V{vehicle.id}: all planned tasks completed")
            return

        next_task = vehicle.route[vehicle.route_index]
        self._start_task(vehicle, next_task)

    def _calculate_score(self, task):
        score = task.value if task.value else 100
        time_taken = max(0, task.complete_time - task.create_time)
        score += max(0, 100 - time_taken * 0.1)

        if task.deadline is not None:
            if task.complete_time <= task.deadline:
                score += (task.deadline - task.complete_time) * 0.5
            else:
                score -= (task.complete_time - task.deadline) * 1.0

        self.total_score += score

    def _check_expired_tasks(self):
        for task in self.pending_tasks[:]:
            if task.status != "PENDING":
                continue
            if task.deadline is not None and self.time > task.deadline:
                task.status = "EXPIRED"
                self.pending_tasks.remove(task)
                self.total_score -= 50
                print(f"[T={self.time}] Task {task.id} expired, -50")

    def _generate_new_tasks(self):
        if _is_static_strategy(self.scheduler) or self.replay_mode:
            return

        if random.random() < config.TASK_GENERATION_PROBABILITY:
            task_id = (
                len(self.completed_tasks)
                + len(self.active_tasks)
                + len(self.pending_tasks)
                + 1
            )
            pickup, delivery = random.sample(list(self.graph.nodes.keys()), 2)
            weight = random.uniform(1, config.MAX_LOAD)
            _, dist = self.graph.get_shortest_path(pickup, delivery)
            deadline = self.time + (dist / config.SPEED) * 3 + 100
            new_task = Task(task_id, self.time, pickup, delivery, weight, deadline=deadline)
            self.pending_tasks.append(new_task)
            self._log_task_creation(new_task)

    def _apply_assignments(self, assignments):
        for vid, task in assignments.items():
            vehicle = next(v for v in self.vehicles if v.id == vid)
            if task in self.pending_tasks:
                self.pending_tasks.remove(task)
                self.active_tasks.append(task)

            path, dist = self.graph.get_shortest_path(vehicle.loc, task.location)
            print(f"[T={self.time}] V{vid} -> Task {task.id}, dist={dist:.1f}")
            vehicle.assign_task(task, path)
            if vehicle.target_node:
                vehicle.distance_to_target = self.graph.get_distance(vehicle.loc, vehicle.target_node)

    def _prepare_run_log(self):
        logs_dir = os.path.join(os.getcwd(), "run_logs")
        os.makedirs(logs_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        return os.path.join(logs_dir, f"map_run_{ts}.txt")

    def _log_map_snapshot(self):
        lines = [
            "=== Map Snapshot ===\n",
            f"Generated at: {datetime.now().isoformat()}\n",
            f"Map size: {config.MAP_WIDTH} x {config.MAP_HEIGHT}\n",
            f"Nodes: {len(self.graph.nodes)}, Edges: {len(list(self.graph.G.edges()))}\n\n",
            "[Nodes]\n",
        ]

        for nid, data in sorted(self.graph.nodes.items(), key=lambda x: x[0]):
            x, y = data["pos"]
            ntype = data.get("type", "intersection")
            lines.append(f"  - Node {nid}: ({x:.2f}, {y:.2f}), type={ntype}\n")

        lines.append("\n[Edges]\n")
        for u, v, attr in sorted(self.graph.G.edges(data=True)):
            lines.append(f"  - {u} <-> {v}, dist={attr.get('weight', 0):.2f}\n")

        lines.append("\n[Stations]\n")
        for s in self.stations:
            lines.append(f"  - Station S{s.id} at node {s.loc}\n")

        lines.append("\n[Vehicle Spawn]\n")
        for v in self.vehicles:
            lines.append(f"  - Vehicle V{v.id} start at node {v.loc}\n")

        lines.append("\n")
        with open(self.run_log_path, "a", encoding="utf-8") as f:
            f.writelines(lines)

    def _log_task_creation(self, task):
        pickup_pos = self.graph.nodes[task.location]["pos"]
        delivery_pos = self.graph.nodes[task.delivery_node_id]["pos"]
        line = (
            f"[T={self.time}] Task {task.id}: "
            f"{task.location}({pickup_pos[0]:.2f},{pickup_pos[1]:.2f})"
            f" -> {task.delivery_node_id}({delivery_pos[0]:.2f},{delivery_pos[1]:.2f}), "
            f"weight={task.weight:.1f}, deadline={task.deadline}\n"
        )
        with open(self.run_log_path, "a", encoding="utf-8") as f:
            f.write(line)

    def export_all_tasks(self, output_path="tasks.json"):
        map_seed = getattr(self, "_map_seed", None)
        if map_seed is None:
            print("[WARN] _map_seed is not set")

        all_tasks = []
        for task_list in [self.completed_tasks, self.active_tasks, self.pending_tasks]:
            for task in task_list:
                all_tasks.append(
                    {
                        "id": task.id,
                        "create_time": task.create_time,
                        "location": task.location,
                        "delivery_node_id": task.delivery_node_id,
                        "final_delivery_node_id": task.final_delivery_node_id,
                        "weight": task.weight,
                        "deadline": task.deadline,
                        "value": task.value,
                        "original_task_id": task.original_task_id,
                        "status": task.status,
                        "_map_seed": map_seed,
                    }
                )

        all_tasks.sort(key=lambda x: x["create_time"])
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(all_tasks, f, indent=2)
        print(f"[EXPORT] exported {len(all_tasks)} tasks to {output_path}")

    def save_results(self):
        results = {
            "strategy_type": (
                "dynamic" if isinstance(self.scheduler, NearestNeighborScheduler) else "static"
            ),
            "total_steps": self.time,
            "total_completed_tasks": len(self.completed_tasks),
            "total_pending_tasks": len(self.pending_tasks),
            "total_delay": self.total_delay,
            "vehicle_stats": [
                {"vehicle_id": v.id, "total_distance": v.total_distance_traveled}
                for v in self.vehicles
            ],
        }

        out = "dynamic_results.json" if results["strategy_type"] == "dynamic" else "static_results.json"
        with open(out, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2)
        print(f"[SAVE] saved results to {out}")

    def _oracle_status_counts(self):
        tasks = list(self.oracle_task_by_id.values())
        completed = len([t for t in tasks if t.status == "COMPLETED"])
        failed = len([t for t in tasks if t.status in ("EXPIRED", "FAILED", "ABANDONED")])
        unserved = len(tasks) - completed - failed
        return completed, failed, unserved

    def log_oracle_end_summary(self):
        if not self.oracle_mode:
            return
        completed, failed, unserved = self._oracle_status_counts()
        print(f"[ORACLE END] completed={completed}")
        print(f"[ORACLE END] failed={failed}")
        print(f"[ORACLE END] unserved={unserved}")

    def run(self, steps):
        for _ in range(steps):
            self.step()

        if isinstance(self.scheduler, NearestNeighborScheduler):
            self.export_all_tasks()

        self.save_results()
