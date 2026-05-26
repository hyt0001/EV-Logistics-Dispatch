"""
遵循 OpenAI Gym 的核心环境（FleetEnv）。

设计要点
--------
1) 状态向量为固定维度统计量：时间归一化 + 全局需求/车辆/电量统计。
2) 动作空间为区域权重向量（长度 = 网格数）。
3) 订单生成使用 Task（location/delivery_node_id/weight/value/deadline），每步按概率生成。
4) Reward 包含：收益、能耗、订单流失惩罚、抛锚惩罚（权重为合理默认值）。
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

import random

import numpy as np

try:
    import gymnasium as gym
    from gymnasium import spaces
    _GYMNASIUM = True
except Exception:
    try:
        import gym
        from gym import spaces
        _GYMNASIUM = False
    except Exception:
        _GYMNASIUM = False

        class _DummyEnv:  # pragma: no cover
            pass

        class _Box:  # pragma: no cover
            def __init__(self, low, high, shape, dtype):
                self.low = low
                self.high = high
                self.shape = shape
                self.dtype = dtype

        class _Spaces:  # pragma: no cover
            Box = _Box

        class _DummyGym:  # pragma: no cover
            Env = _DummyEnv

        gym = _DummyGym()
        spaces = _Spaces()

from utils.logger_system import ensure, log_msg

from EV_Logistics_System.core.entities import Task

from .map_manager import MapManager
from .vehicle import Vehicle
from .charging_station import ChargingStation
from .order_dispatcher import OrderDispatcher


class FleetEnv(gym.Env):
    """
    强化学习核心环境（MVP）。
    """

    metadata = {"render_modes": []}

    def __init__(self, config: Dict):
        super().__init__()
        self.config = dict(config)

        # 时间与步长
        self.dt = int(self.config.get("dt", 5))
        self.max_time = int(self.config.get("max_time", 1000))
        ensure(self.dt > 0, "dt 必须为正整数", dt=self.dt)
        ensure(self.max_time > 0, "max_time 必须为正整数", max_time=self.max_time)

        # 地图与派单
        self.map_manager = MapManager(self.config)
        self.dispatcher = OrderDispatcher(self.map_manager, soc_min=0.15, use_hungarian=True)

        # 车队与充电站
        self.num_vehicles = int(self.config.get("num_vehicles", 5))
        self.num_stations = int(self.config.get("num_stations", 2))
        self.battery_capacity = float(self.config.get("battery_capacity", 100.0))
        self.max_load = float(self.config.get("max_load", 50.0))
        self.speed = float(self.config.get("speed", 10.0))
        self.energy_consumption = float(self.config.get("energy_consumption", 0.5))
        self.charging_speed = float(self.config.get("charging_speed", 5.0))

        # 订单生成
        self.task_generation_prob = float(self.config.get("task_generation_prob", 0.3))
        self.max_task_weight = float(self.config.get("max_task_weight", 10.0))
        self.max_task_value = float(self.config.get("max_task_value", 10.0))
        self.max_task_deadline = int(self.config.get("max_task_deadline", 200))

        # Reward 权重（合理默认值，可在 config 覆盖）
        self.reward_delivery = float(self.config.get("reward_delivery", 10.0))
        self.reward_value_scale = float(self.config.get("reward_value_scale", 1.0))
        self.cost_energy = float(self.config.get("cost_energy", 0.05))
        self.penalty_expired = float(self.config.get("penalty_expired", 5.0))
        self.penalty_dead = float(self.config.get("penalty_dead", 20.0))

        # 状态向量：固定维度统计量
        self.state_dim = int(self.config.get("state_dim", 8))

        # 动作空间：区域权重向量（长度=网格数）
        self.action_dim = int(self.config.get("action_dim", self.map_manager.num_grids))
        ensure(self.action_dim == self.map_manager.num_grids, "action_dim 必须等于网格数", action_dim=self.action_dim)

        self.observation_space = spaces.Box(low=0.0, high=1.0, shape=(self.state_dim,), dtype=np.float32)
        self.action_space = spaces.Box(low=-1.0, high=1.0, shape=(self.action_dim,), dtype=np.float32)

        # 运行期状态
        self.time = 0
        self.next_task_id = 1
        self.vehicles: List[Vehicle] = []
        self.stations: List[ChargingStation] = []
        self.pending_tasks: List[Task] = []
        self.completed_tasks: List[Task] = []
        self.expired_tasks: List[Task] = []
        self.dead_vehicle = False
        self.dead_penalty_applied = False

        self.reset()

    # Phase 1: 环境生命周期 ----------------------------------------------
    def reset(self, seed: Optional[int] = None, options: Optional[Dict] = None):
        if seed is not None:
            random.seed(seed)
            np.random.seed(seed)

        self.time = 0
        self.next_task_id = 1
        self.pending_tasks = []
        self.completed_tasks = []
        self.expired_tasks = []
        self.dead_vehicle = False
        self.dead_penalty_applied = False

        self.vehicles = self._spawn_vehicles(self.num_vehicles)
        self.stations = self._spawn_stations(self.num_stations)

        obs = self._get_state()
        if _GYMNASIUM:
            return obs, {}
        return obs

    def step(self, action: Sequence[float]):
        # 1) 生成订单
        current_orders = self._generate_orders(self.time)
        self.pending_tasks.extend(current_orders)

        # 2) 低电量车辆优先去充电
        self._dispatch_to_charge()

        # 3) 派单
        assignments = self.dispatcher.dispatch(action, self.vehicles, current_orders)

        # 4) 应用任务与推进车辆
        step_distance = 0.0
        for v in self.vehicles:
            task = assignments.get(v.id)
            if task is not None and v.status == Vehicle.STATUS_IDLE:
                # 设置目标为订单位置
                v.target_node = task.location
                v.status = Vehicle.STATUS_DISPATCH
            step_distance += v.move(dt=self.dt, map_manager=self.map_manager)
            # 抵达充电站则进入队列
            if v.status == Vehicle.STATUS_CHARGING:
                for s in self.stations:
                    if v.loc == s.loc:
                        s.join_queue(v)
                        break
            if v.battery <= 0:
                self.dead_vehicle = True
                if not self.dead_penalty_applied:
                    self.dead_penalty_applied = True

        # 5) 充电站推进
        for s in self.stations:
            s.step(dt=self.dt)

        # 6) 处理订单状态
        self._update_tasks()

        # 7) 时间推进
        self.time += self.dt
        # 为派单提供当前时间（用于 deadline 加权）
        self.map_manager.current_time = self.time

        # 8) 计算奖励
        energy_cost = self._energy_cost(step_distance)
        reward = self._calculate_reward(energy_cost)
        if self.dead_penalty_applied:
            reward -= self.penalty_dead
            self.dead_penalty_applied = False
        done = self.time >= self.max_time
        info = {
            "served_rate": self._served_rate(),
            "avg_soc": self._avg_soc(),
            "expired": len(self.expired_tasks),
        }

        obs = self._get_state()
        if _GYMNASIUM:
            return obs, reward, done, False, info
        return obs, reward, done, info

    # Phase 2: 订单生成与状态更新 ------------------------------------------
    def _generate_orders(self, time_step: int) -> List[Task]:
        orders: List[Task] = []
        if random.random() > self.task_generation_prob:
            return orders

        # 随机生成一单
        origin = random.randint(0, self.map_manager.num_grids - 1)
        dest = random.randint(0, self.map_manager.num_grids - 1)
        weight = random.uniform(1.0, self.max_task_weight)
        value = random.uniform(1.0, self.max_task_value)
        deadline = time_step + random.randint(1, self.max_task_deadline)

        task = Task(
            task_id=self.next_task_id,
            create_time=time_step,
            location=origin,
            delivery_node_id=dest,
            weight=weight,
            deadline=deadline,
            value=value,
        )
        self.next_task_id += 1
        orders.append(task)
        return orders

    def _update_tasks(self) -> None:
        # 简化：若车辆到达订单位置，则视为完成（MVP）
        for task in self.pending_tasks[:]:
            for v in self.vehicles:
                if v.loc == task.location and v.status == Vehicle.STATUS_IDLE:
                    task.status = "COMPLETED"
                    self.pending_tasks.remove(task)
                    self.completed_tasks.append(task)
                    break

        # 过期订单
        for task in self.pending_tasks[:]:
            if task.deadline is not None and self.time > task.deadline:
                task.status = "EXPIRED"
                self.pending_tasks.remove(task)
                self.expired_tasks.append(task)

    # Phase 3: Reward 与状态向量 ------------------------------------------
    def _calculate_reward(self, energy_cost: float) -> float:
        reward = 0.0

        # 收益：本步新完成订单 + 价值
        for task in self.completed_tasks:
            if task.complete_time is None:
                reward += self.reward_delivery
                reward += task.value * self.reward_value_scale
                task.complete_time = self.time

        reward -= self.cost_energy * energy_cost

        # 订单流失惩罚
        reward -= self.penalty_expired * len(self.expired_tasks)

        return reward

    def _get_state(self) -> np.ndarray:
        """
        固定维度统计量：
        [time_norm, pending_ratio, completed_ratio, expired_ratio,
         idle_ratio, avg_soc, avg_load_ratio, station_load_ratio]
        """
        time_norm = min(self.time / max(self.max_time, 1), 1.0)

        pending_ratio = len(self.pending_tasks) / max(self.num_vehicles, 1)
        completed_ratio = len(self.completed_tasks) / max(self.num_vehicles, 1)
        expired_ratio = len(self.expired_tasks) / max(self.num_vehicles, 1)

        idle_cnt = len([v for v in self.vehicles if v.status == Vehicle.STATUS_IDLE])
        idle_ratio = idle_cnt / max(self.num_vehicles, 1)

        avg_soc = self._avg_soc()
        avg_load_ratio = self._avg_load_ratio()
        station_load_ratio = self._station_load_ratio()

        vec = np.array(
            [
                time_norm,
                pending_ratio,
                completed_ratio,
                expired_ratio,
                idle_ratio,
                avg_soc,
                avg_load_ratio,
                station_load_ratio,
            ],
            dtype=np.float32,
        )

        # 若 state_dim 与默认 8 不一致，进行裁剪/填充
        if self.state_dim != 8:
            if self.state_dim < 8:
                vec = vec[: self.state_dim]
            else:
                pad = np.zeros((self.state_dim - 8,), dtype=np.float32)
                vec = np.concatenate([vec, pad], axis=0)
        return vec

    # Phase 4: 统计辅助 ----------------------------------------------------
    def _served_rate(self) -> float:
        total = len(self.completed_tasks) + len(self.expired_tasks) + len(self.pending_tasks)
        if total == 0:
            return 0.0
        return len(self.completed_tasks) / total

    def _avg_soc(self) -> float:
        if not self.vehicles:
            return 0.0
        ratios = [(v.battery / max(v.max_battery, 1e-6)) for v in self.vehicles]
        return float(sum(ratios) / len(ratios))

    def _avg_load_ratio(self) -> float:
        if not self.vehicles:
            return 0.0
        ratios = [(v.current_load / max(v.capacity, 1e-6)) for v in self.vehicles]
        return float(sum(ratios) / len(ratios))

    def _station_load_ratio(self) -> float:
        if not self.stations:
            return 0.0
        ratios = []
        for s in self.stations:
            ratios.append(len(s.charging_vehicles) / max(s.num_plugs, 1))
        return float(sum(ratios) / len(ratios))

    def _energy_cost(self, step_distance: float) -> float:
        """
        按实际移动距离计算能耗成本。
        """
        avg_consumption = float(self.energy_consumption)
        return step_distance * avg_consumption

    def _dispatch_to_charge(self) -> None:
        """
        低电量车辆优先去最近充电站。
        """
        if not self.stations:
            return
        threshold = float(self.config.get("soc_charge_threshold", 0.2))
        for v in self.vehicles:
            if v.status != Vehicle.STATUS_IDLE:
                continue
            if v.max_battery <= 0:
                continue
            soc_ratio = v.battery / v.max_battery
            if soc_ratio >= threshold:
                continue
            nearest = min(self.stations, key=lambda s: self.map_manager.get_distance(v.loc, s.loc))
            v.target_node = nearest.loc
            v.status = Vehicle.STATUS_CHARGING

    # Phase 5: 生成实体 ----------------------------------------------------
    def _spawn_vehicles(self, n: int) -> List[Vehicle]:
        vehicles: List[Vehicle] = []
        for i in range(n):
            start_loc = random.randint(0, self.map_manager.num_grids - 1)
            v = Vehicle(
                vehicle_id=i,
                loc=start_loc,
                max_battery=self.battery_capacity,
                max_load=self.max_load,
                speed=self.speed,
                energy_consumption=self.energy_consumption,
            )
            vehicles.append(v)
        return vehicles

    def _spawn_stations(self, n: int) -> List[ChargingStation]:
        stations: List[ChargingStation] = []
        for i in range(n):
            loc = random.randint(0, self.map_manager.num_grids - 1)
            s = ChargingStation(
                station_id=i,
                loc=loc,
                num_plugs=int(self.config.get("num_plugs", 2)),
                charge_speed=self.charging_speed,
            )
            stations.append(s)
        return stations
