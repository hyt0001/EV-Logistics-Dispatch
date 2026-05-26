"""
LogisticsEnv — Gym-compatible environment for dynamic EV logistics dispatching.

新增功能
────────
• graphml_path 参数：传入 OSM graphml 文件路径后，环境将使用真实路网
  而非随机生成图。真实路网在 __init__ 时加载一次，之后每次 reset() 均
  复用相同拓扑（仅重置节点类型标记、充电站位置、车辆起点）。
• 动作空间结构不变：(vehicle_id, target_id) 扁平化离散空间。
• 支持协同分拆（cooperative split）：超载任务自动拆分。
"""

import random
from typing import List, Optional

import numpy as np

try:
    import gymnasium as gym
    from gymnasium import spaces
    _GYMNASIUM = True
except ImportError:
    try:
        import gym
        from gym import spaces
        _GYMNASIUM = False
    except ImportError:
        _GYMNASIUM = False

        class _DummyEnv:
            pass

        class _Box:
            def __init__(self, low, high, shape, dtype):
                self.low = low; self.high = high
                self.shape = shape; self.dtype = dtype

        class _Discrete:
            def __init__(self, n):
                self.n = n

        class _Spaces:
            Box = _Box
            Discrete = _Discrete

        class _DummyGym:
            Env = _DummyEnv

        gym = _DummyGym()
        spaces = _Spaces()

from EV_Logistics_System import config
from EV_Logistics_System.core.map_graph import Graph
from EV_Logistics_System.core.entities import Vehicle, Task, ChargingStation


class LogisticsEnv(gym.Env):
    """
    Centralized DQN environment for EV logistics on either a synthetic random
    map or a real OSM street network (Guangzhou University City).

    Parameters
    ----------
    max_tasks : int
        Maximum number of candidate tasks visible in the observation at once.
    max_steps : int | None
        Episode length in simulation steps; defaults to config.TOTAL_SIMULATION_TIME.
    seed : int | None
        Random seed.
    graphml_path : str | None
        Path to an osmnx-exported graphml file.  When provided the environment
        switches to *OSM mode*: the real road graph is loaded once and reused
        across all episodes.  Vehicle start positions and charging-station
        locations are still randomised each episode.
    """

    metadata = {"render_modes": []}

    def __init__(
        self,
        max_tasks: int = 10,
        max_steps: Optional[int] = None,
        seed: Optional[int] = None,
        graphml_path: Optional[str] = None,
    ):
        super().__init__()
        self.max_tasks  = int(max_tasks)
        self.max_steps  = int(max_steps) if max_steps is not None else int(config.TOTAL_SIMULATION_TIME)
        self.seed_value = 42 if seed is None else seed
        self.graphml_path = graphml_path

        # ── Graph setup ──────────────────────────────────────────────────
        self.graph  = Graph()
        self._use_osm = False

        if graphml_path:
            # Load once; reuse across episodes
            self._osm_node_ids = self.graph.load_from_graphml(
                graphml_path, config.MAP_WIDTH, config.MAP_HEIGHT
            )
            self._use_osm = True
            print(f"[Env] OSM mode active  ({len(self._osm_node_ids)} nodes)")
        # ────────────────────────────────────────────────────────────────

        self.vehicles:        List[Vehicle]         = []
        self.stations:        List[ChargingStation] = []
        self.pending_tasks:   List[Task]            = []
        self.active_tasks:    List[Task]            = []
        self.completed_tasks: List[Task]            = []
        self.expired_tasks:   List[Task]            = []

        self.time         = 0
        self.next_task_id = 1
        self.dead_vehicle = False

        # ── Reward coefficients ──────────────────────────────────────────
        self.reward_delivery    =  5.0
        self.reward_time_decay  =  0.01
        self.reward_value_scale =  0.05
        self.reward_expired     = -2.0
        self.reward_distance    = -0.01
        self.reward_low_battery = -0.2
        self.reward_charge      =  1.0
        self.reward_dead        = -10.0
        self.reward_invalid     = -1.0
        self.reward_collaborate =  1.0
        self.reward_noop        = -0.05

        # ── Observation / action dimensions ─────────────────────────────
        self.num_vehicles        = int(config.NUM_VEHICLES)
        self.num_stations        = int(config.NUM_STATIONS)
        self.per_vehicle_features = 6
        self.per_task_features    = 7
        self.per_station_features = 4

        obs_len = (
            1
            + self.num_vehicles * self.per_vehicle_features
            + self.max_tasks    * self.per_task_features
            + self.num_stations * self.per_station_features
        )

        self.observation_space = spaces.Box(
            low=-np.inf, high=np.inf, shape=(obs_len,), dtype=np.float32
        )

        self.per_vehicle_action = self.max_tasks + self.num_stations + 1
        self.action_space = spaces.Discrete(
            self.num_vehicles * self.per_vehicle_action
        )

        self._task_candidates: List[Task] = []
        self._action_mask = np.ones(self.action_space.n, dtype=np.bool_)

        random.seed(self.seed_value)
        np.random.seed(self.seed_value)

    # ====================================================================
    # Public API
    # ====================================================================
    def reset(self, seed=None, options=None):
        if seed is None:
            seed = self.seed_value
        random.seed(seed)
        np.random.seed(seed)

        self.time             = 0
        self.next_task_id     = 1
        self.pending_tasks    = []
        self.active_tasks     = []
        self.completed_tasks  = []
        self.expired_tasks    = []
        self.dead_vehicle     = False

        # ── Map ──────────────────────────────────────────────────────────
        if self._use_osm:
            # Real map: clear per-episode node annotations only
            self.graph.reset_node_types()
        else:
            # Synthetic map: regenerate each episode
            self.graph.generate_random_map(
                config.NUM_NODES,
                config.MAP_WIDTH,
                config.MAP_HEIGHT,
                config.CONNECTION_RADIUS,
            )

        node_list = list(self.graph.nodes.keys())

        # ── Charging stations ────────────────────────────────────────────
        station_nodes = random.sample(node_list, min(config.NUM_STATIONS, len(node_list)))
        self.stations = []
        for i, node_id in enumerate(station_nodes):
            self.graph.nodes[node_id]['type'] = 'station'
            station = ChargingStation(
                i, node_id,
                capacity=2,
                charging_speed=config.CHARGING_SPEED,
            )
            self.stations.append(station)

        # ── Vehicles ─────────────────────────────────────────────────────
        self.vehicles = []
        start_nodes = random.choices(node_list, k=config.NUM_VEHICLES)
        for i in range(config.NUM_VEHICLES):
            v = Vehicle(
                i, start_nodes[i],
                config.BATTERY_CAPACITY,
                config.MAX_LOAD,
                config.SPEED,
                config.ENERGY_CONSUMPTION,
            )
            self.vehicles.append(v)

        obs  = self._get_obs()
        info = {"action_mask": self.get_action_mask()}
        if _GYMNASIUM:
            return obs, info
        return obs

    def step(self, action):
        reward    = 0.0
        done      = False
        truncated = False
        info      = {}

        self.time += 1

        self._generate_new_tasks()
        reward += self._apply_action(action)
        reward += self._update_vehicles_movement()

        for station in self.stations:
            station.step()

        reward += self._expire_tasks()

        if self.dead_vehicle:
            done = True
        if self.time >= self.max_steps:
            done = True
            truncated = True

        obs = self._get_obs()
        info["action_mask"] = self.get_action_mask()

        # Clamp reward for training stability
        reward = max(-10.0, min(10.0, reward))

        if _GYMNASIUM:
            return obs, reward, done, truncated, info
        return obs, reward, done, info

    def get_action_mask(self):
        self._build_action_mask()
        return self._action_mask.copy()

    # ====================================================================
    # Internal helpers
    # ====================================================================
    def _generate_new_tasks(self):
        if random.random() < config.TASK_GENERATION_PROBABILITY:
            nodes = list(self.graph.nodes.keys())
            pickup, delivery = random.sample(nodes, 2)
            weight = random.uniform(1.0, config.MAX_LOAD * 1.8)

            _, dist = self.graph.get_shortest_path(pickup, delivery)
            deadline = self.time + (dist / max(config.SPEED, 1e-6)) * 3.0 + 100
            value    = 10.0 + dist * 0.2

            task = Task(
                self._new_task_id(), self.time,
                pickup, delivery, weight,
                deadline=deadline, value=value,
            )
            self.pending_tasks.append(task)

    def _new_task_id(self):
        tid = self.next_task_id
        self.next_task_id += 1
        return tid

    def _select_candidate_tasks(self):
        if not self.pending_tasks:
            self._task_candidates = []
            return

        def task_key(t: Task):
            time_left = t.deadline - self.time if t.deadline else 1e9
            return (time_left, -t.value)

        sorted_tasks = sorted(self.pending_tasks, key=task_key)
        self._task_candidates = sorted_tasks[: self.max_tasks]

    def _build_action_mask(self):
        self._select_candidate_tasks()
        mask = np.zeros(self.action_space.n, dtype=np.bool_)

        for v in self.vehicles:
            base = v.id * self.per_vehicle_action

            # NOOP always allowed
            mask[base + self.per_vehicle_action - 1] = True

            if v.status != "IDLE":
                continue

            # Task actions
            for i, task in enumerate(self._task_candidates):
                dist_pickup   = self.graph.get_distance(v.loc, task.location)
                dist_delivery = self.graph.get_distance(task.location, task.delivery_node_id)
                if dist_pickup == float('inf') or dist_delivery == float('inf'):
                    continue
                total_dist = dist_pickup + dist_delivery + 30.0
                if v.battery < total_dist * v.energy_consumption * 0.8:
                    continue
                mask[base + i] = True

            # Station actions
            for j, st in enumerate(self.stations):
                dist_station = self.graph.get_distance(v.loc, st.loc)
                if dist_station == float('inf'):
                    continue
                if v.battery >= v.max_battery:
                    continue
                mask[base + self.max_tasks + j] = True

        self._action_mask = mask

    def _cost_benefit_score(self, vehicle: Vehicle, task: Task, dist_pickup: float, dist_delivery: float) -> float:
        """
        计算性价比优先策略的评分（与 core/strategies.py 保持一致）。
        Ratio = value / (dist_pickup + 0.5 * dist_delivery + 1.0)
        Deadline 权重：
        - 来不及完成：* 0.1
        - 紧迫：* 1.5
        """
        ratio = task.value / (dist_pickup + 0.5 * dist_delivery + 1.0)
        if task.deadline is not None:
            time_left = task.deadline - self.time
            travel_time = (dist_pickup + dist_delivery) / max(vehicle.speed, 1e-6)
            if time_left <= travel_time:
                ratio *= 0.1
            elif time_left <= travel_time * 1.5:
                ratio *= 1.5
        return ratio

    def select_cost_benefit_action(self) -> int:
        """
        基于性价比优先策略选择动作（适用于 OSM 模式与随机模式）。
        返回 action 索引，保证满足 action_mask。
        """
        self._build_action_mask()

        best_action = None
        best_score = -1e18

        # Phase 1: 按性价比在可行动作中选最优任务
        for v in self.vehicles:
            if v.status != "IDLE":
                continue
            base = v.id * self.per_vehicle_action
            for i, task in enumerate(self._task_candidates):
                action = base + i
                if not self._action_mask[action]:
                    continue
                dist_pickup = self.graph.get_distance(v.loc, task.location)
                dist_delivery = self.graph.get_distance(task.location, task.delivery_node_id)
                if dist_pickup == float('inf') or dist_delivery == float('inf'):
                    continue
                score = self._cost_benefit_score(v, task, dist_pickup, dist_delivery)
                if score > best_score:
                    best_score = score
                    best_action = action

        if best_action is not None:
            return best_action

        # Phase 2: 无任务可接时，低电量车优先去最近充电站
        best_station_action = None
        best_station_dist = float("inf")
        for v in self.vehicles:
            if v.status != "IDLE":
                continue
            if v.battery >= v.max_battery:
                continue
            base = v.id * self.per_vehicle_action
            for j, st in enumerate(self.stations):
                action = base + self.max_tasks + j
                if not self._action_mask[action]:
                    continue
                dist_station = self.graph.get_distance(v.loc, st.loc)
                if dist_station < best_station_dist:
                    best_station_dist = dist_station
                    best_station_action = action

        if best_station_action is not None:
            return best_station_action

        # Phase 3: 兜底 NOOP
        for v in self.vehicles:
            base = v.id * self.per_vehicle_action
            noop_action = base + self.per_vehicle_action - 1
            if noop_action < self.action_space.n and self._action_mask[noop_action]:
                return noop_action
        return 0

    def _apply_action(self, action: int) -> float:
        if action < 0 or action >= self.action_space.n:
            return self.reward_invalid

        self._build_action_mask()
        if not self._action_mask[action]:
            return self.reward_invalid

        vehicle_idx = action // self.per_vehicle_action
        local       = action %  self.per_vehicle_action

        v = self.vehicles[vehicle_idx]
        if v.status != "IDLE":
            return self.reward_invalid

        # NOOP
        if local == self.per_vehicle_action - 1:
            return self.reward_noop

        # Task assignment
        if local < self.max_tasks:
            if local >= len(self._task_candidates):
                return self.reward_invalid
            return self._assign_task(v, self._task_candidates[local])

        # Station assignment
        station_idx = local - self.max_tasks
        if station_idx < len(self.stations):
            station = self.stations[station_idx]
            path, _ = self.graph.get_shortest_path(v.loc, station.loc)
            if not path:
                return self.reward_invalid
            v.status = "MOVING_TO_STATION"
            v.set_path(path)
            return 0.0

        return self.reward_invalid

    def _assign_task(self, vehicle: Vehicle, task: Task) -> float:
        if task not in self.pending_tasks:
            return self.reward_invalid

        self.pending_tasks.remove(task)

        reward        = 0.0
        assigned_task = task

        # Cooperative split if weight exceeds capacity
        if task.weight > vehicle.capacity:
            assigned_weight   = vehicle.capacity
            remaining_weight  = task.weight - assigned_weight
            assigned_value    = task.value * (assigned_weight / task.weight)
            remaining_value   = task.value - assigned_value

            assigned_task = Task(
                self._new_task_id(), task.create_time,
                task.location, task.delivery_node_id, assigned_weight,
                deadline=task.deadline, value=assigned_value,
            )
            remaining_task = Task(
                self._new_task_id(), task.create_time,
                task.location, task.delivery_node_id, remaining_weight,
                deadline=task.deadline, value=remaining_value,
            )
            self.pending_tasks.append(remaining_task)
            reward += self.reward_collaborate

        self.active_tasks.append(assigned_task)
        path, _ = self.graph.get_shortest_path(vehicle.loc, assigned_task.location)
        vehicle.assign_task(assigned_task, path)
        return reward

    def _update_vehicles_movement(self) -> float:
        reward = 0.0
        for v in self.vehicles:
            if v.status in ["CHARGING", "WAITING", "IDLE"]:
                if v.status == "IDLE" and v.battery < v.max_battery * 0.2:
                    reward += self.reward_low_battery
                continue

            if v.target_node is not None and v.distance_to_target < 0:
                dist = self.graph.get_distance(v.loc, v.target_node)
                v.distance_to_target = dist

            if v.target_node is not None:
                move_dist            = min(v.speed, v.distance_to_target)
                v.distance_to_target -= move_dist
                v.total_distance_traveled += move_dist
                v.consume_energy(move_dist)
                reward += self.reward_distance * move_dist

                if v.battery <= 0:
                    v.battery = 0
                    v.status  = "DISABLED"
                    self.dead_vehicle = True
                    reward += self.reward_dead
                    continue

                if v.distance_to_target <= 0:
                    v.loc = v.target_node
                    v.arrive_at_destination()
                    reward += self._handle_arrival(v)

                    if v.path and v.status not in ["IDLE", "WAITING", "CHARGING"]:
                        if v.target_node is None:
                            v.next_hop()
                        if v.target_node is not None:
                            dist = self.graph.get_distance(v.loc, v.target_node)
                            v.distance_to_target = dist

        return reward

    def _handle_arrival(self, vehicle: Vehicle) -> float:
        reward = 0.0

        if vehicle.status == "MOVING_TO_PICKUP":
            if vehicle.current_task and vehicle.loc == vehicle.current_task.location:
                vehicle.current_task.pickup_time = self.time
                path, _ = self.graph.get_shortest_path(
                    vehicle.loc, vehicle.current_task.delivery_node_id
                )
                vehicle.status = "MOVING_TO_DELIVERY"
                vehicle.set_path(path)

        elif vehicle.status == "MOVING_TO_DELIVERY":
            if vehicle.current_task and vehicle.loc == vehicle.current_task.delivery_node_id:
                task              = vehicle.current_task
                task.complete_time = self.time
                task.status        = "COMPLETED"

                if task in self.active_tasks:
                    self.active_tasks.remove(task)
                self.completed_tasks.append(task)

                time_taken = max(1.0, task.complete_time - task.create_time)
                base  = self.reward_delivery
                decay = np.exp(-self.reward_time_decay * time_taken)
                reward += base * decay
                reward += task.value * self.reward_value_scale

                if task.deadline is not None:
                    if task.complete_time <= task.deadline:
                        reward += (task.deadline - task.complete_time) * 0.01

                vehicle.current_task = None
                vehicle.status       = "IDLE"

        elif vehicle.status == "MOVING_TO_STATION":
            station = next((s for s in self.stations if s.loc == vehicle.loc), None)
            if station:
                if vehicle.battery < vehicle.max_battery * 0.2:
                    reward += self.reward_charge
                station.join_queue(vehicle)

        return reward

    def _expire_tasks(self) -> float:
        reward = 0.0
        for task in self.pending_tasks[:]:
            if task.deadline and self.time > task.deadline:
                task.status = "EXPIRED"
                self.pending_tasks.remove(task)
                self.expired_tasks.append(task)
                reward += self.reward_expired
        return reward

    def _get_obs(self) -> np.ndarray:
        self._select_candidate_tasks()

        # Use map bounds from Graph (set by whichever loader was used)
        mw = max(self.graph.map_width,  1)
        mh = max(self.graph.map_height, 1)

        obs: list = []

        # Normalised global time
        obs.append(self.time / max(self.max_steps, 1))

        # Vehicle features
        for v in self.vehicles:
            x, y = self.graph.nodes[v.loc]['pos']
            obs.extend([
                x / mw,
                y / mh,
                v.battery      / max(v.max_battery, 1e-6),
                v.current_load / max(v.capacity,    1e-6),
                1.0 if v.status == "IDLE" else 0.0,
                1.0 if v.status in ["CHARGING", "WAITING"] else 0.0,
            ])

        # Task features (padded to max_tasks)
        for i in range(self.max_tasks):
            if i < len(self._task_candidates):
                t = self._task_candidates[i]
                px, py = self.graph.nodes[t.location]['pos']
                dx, dy = self.graph.nodes[t.delivery_node_id]['pos']
                time_left = (t.deadline - self.time) if t.deadline else self.max_steps
                obs.extend([
                    px / mw, py / mh,
                    dx / mw, dy / mh,
                    t.weight / max(config.MAX_LOAD, 1e-6),
                    t.value  / 100.0,
                    time_left / max(self.max_steps, 1),
                ])
            else:
                obs.extend([0.0] * self.per_task_features)

        # Station features
        for s in self.stations:
            x, y = self.graph.nodes[s.loc]['pos']
            obs.extend([
                x / mw,
                y / mh,
                len(s.queue)             / max(s.capacity, 1),
                len(s.charging_vehicles) / max(s.capacity, 1),
            ])

        return np.array(obs, dtype=np.float32)
