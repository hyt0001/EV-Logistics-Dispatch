"""
车辆类（Vehicle）。

职责
----
1) 维护单辆车的状态机：IDLE / PICKUP / DELIVERY / DISPATCH / CHARGING。
2) 按步长移动并更新电量（SOC）。
3) 与 MapManager 协作完成距离与 ETA 计算。

兼容性说明
----------
尽量兼容 `EV_Logistics_System/core/entities.py` 中的 Vehicle 接口：
- 字段：id, loc, max_battery, battery, capacity, current_load, speed,
        energy_consumption, status, current_task, path, target_node,
        distance_to_target, visual_path, total_distance_traveled, just_arrived
- 方法：assign_task, set_path, next_hop, arrive_at_destination, charge,
        consume_energy, __repr__
"""

from __future__ import annotations

from typing import Any, List, Optional, Sequence, Tuple, Union
import math

from utils.logger_system import ensure, log_msg

from .map_manager import MapManager

Coord2D = Tuple[float, float]
Loc = Union[int, Coord2D]


class Vehicle:
    """
    单辆车实体。

    参数
    ----
    vehicle_id:
        车辆 ID。
    loc:
        初始位置（grid_id 或 (x, y) 米制坐标）。
    max_battery:
        电池容量（SOC 上限）。
    max_load:
        最大载重。
    speed:
        速度（米/步）。
    energy_consumption:
        单位距离耗电（SOC/米）。
    """

    # 允许的状态集合（固定 5 种）
    STATUS_IDLE = "IDLE"
    STATUS_PICKUP = "PICKUP"
    STATUS_DELIVERY = "DELIVERY"
    STATUS_DISPATCH = "DISPATCH"
    STATUS_CHARGING = "CHARGING"

    def __init__(
        self,
        vehicle_id: int,
        loc: Loc,
        max_battery: float,
        max_load: float,
        speed: float,
        energy_consumption: float,
    ) -> None:
        ensure(max_battery > 0, "max_battery 必须为正数", max_battery=max_battery)
        ensure(max_load >= 0, "max_load 不能为负数", max_load=max_load)
        ensure(speed > 0, "speed 必须为正数", speed=speed)
        ensure(energy_consumption >= 0, "energy_consumption 不能为负数", energy_consumption=energy_consumption)

        self.id = int(vehicle_id)
        self.loc: Loc = loc
        self.max_battery = float(max_battery)
        self.battery = float(max_battery)
        self.capacity = float(max_load)
        self.current_load = 0.0
        self.speed = float(speed)
        self.energy_consumption = float(energy_consumption)

        self.status = self.STATUS_IDLE
        self.current_task: Optional[Any] = None

        # 路径与目标（与 EV_Logistics_System 接口对齐）
        self.path: List[Loc] = []
        self.target_node: Optional[Loc] = None
        self.distance_to_target = 0.0
        self.visual_path: List[Loc] = []
        self.total_distance_traveled = 0.0
        self.just_arrived = False

    # Phase 1: 任务与路径设置 ---------------------------------------------
    def assign_task(self, task: Any, path_to_pickup: Sequence[Loc]) -> None:
        """
        分配任务（兼容 EV_Logistics_System 接口）。

        说明
        ----
        进入 PICKUP 状态并设置到取货点的路径。
        """
        self.current_task = task
        self.status = self.STATUS_PICKUP
        if task is not None:
            try:
                task.status = "IN_PROGRESS"
                task.assigned_vehicle_id = self.id
            except Exception:
                log_msg("WARNING", "任务对象不支持 status/assigned_vehicle_id 字段", task_type=str(type(task)))
        self.set_path(path_to_pickup)

    def set_path(self, path: Sequence[Loc]) -> None:
        """
        设置路径（兼容 EV_Logistics_System 接口）。
        """
        self.path = list(path) if path else []
        self.visual_path = list(self.path)

        # 移除起点（若与当前位置一致）
        if self.path and self.path[0] == self.loc:
            self.path.pop(0)
        if self.visual_path and self.visual_path[0] == self.loc:
            self.visual_path.pop(0)

        if self.path:
            self.next_hop()
        else:
            self.target_node = None
            self.distance_to_target = 0.0
            self.just_arrived = True

    def next_hop(self) -> None:
        """
        前进到路径中的下一个节点（兼容 EV_Logistics_System 接口）。
        """
        if not self.path:
            self.target_node = None
            self.distance_to_target = 0.0
            self.just_arrived = True
            return

        self.target_node = self.path.pop(0)
        self.distance_to_target = -1.0
        self.visual_path = [self.target_node] + list(self.path)

    def arrive_at_destination(self) -> None:
        """
        抵达目标节点（兼容 EV_Logistics_System 接口）。
        """
        self.target_node = None
        self.distance_to_target = 0.0
        self.visual_path = []
        self.just_arrived = True

    # Phase 2: 运动与电量 ---------------------------------------------------
    def move(self, dt: int, map_manager: MapManager) -> float:
        """
        根据时间步长 dt 移动车辆并更新电量。

        规则
        ----
        1) CHARGING/IDLE 不移动。
        2) 未设置目标则不移动。
        3) 按 speed * dt 计算可移动距离。
        4) 达到/超过目标距离则到达并转为 IDLE（若不是 CHARGING）。
        """
        ensure(dt >= 0, "dt 不能为负数", dt=dt)

        # Phase 1: 状态过滤
        if self.status in [self.STATUS_IDLE, self.STATUS_CHARGING]:
            return 0.0

        if self.target_node is None:
            return 0.0

        # Phase 2: 计算剩余距离
        if self.distance_to_target <= 0:
            self.distance_to_target = map_manager.get_distance(self.loc, self.target_node)
        if math.isinf(self.distance_to_target):
            return 0.0

        distance_can_move = self.speed * dt
        if distance_can_move <= 0:
            return 0.0

        # Phase 3: 能量消耗与位置更新
        distance_moved = min(distance_can_move, self.distance_to_target)
        self._consume_battery(distance_moved)
        self.total_distance_traveled += distance_moved

        if distance_moved >= self.distance_to_target:
            # 抵达目标
            self.loc = self.target_node
            self.arrive_at_destination()
            if self.status != self.STATUS_CHARGING:
                self.status = self.STATUS_IDLE
        else:
            # 未到达：位置保持上一个节点（loc 代表上一个节点）
            self.distance_to_target -= distance_moved
        return distance_moved

    def charge(self, amount: float) -> None:
        """
        充电增加电量（兼容 EV_Logistics_System 接口）。
        """
        ensure(amount >= 0, "charge amount 不能为负数", amount=amount)
        self.battery += amount
        if self.battery > self.max_battery:
            self.battery = self.max_battery

    def consume_energy(self, distance: float) -> None:
        """
        根据行驶距离扣减电量（兼容 EV_Logistics_System 接口）。
        """
        self._consume_battery(distance)

    def _consume_battery(self, distance: float) -> None:
        """
        内部电量扣减逻辑。
        """
        ensure(distance >= 0, "distance 不能为负数", distance=distance)
        cost = distance * self.energy_consumption
        self.battery -= cost
        if self.battery < 0:
            self.battery = 0.0

    # Phase 3: 辅助 --------------------------------------------------------
    def __repr__(self) -> str:
        """
        调试输出：例如 [车05 | SOC 80% | 状态 CHARGING | 位置 网格1]
        """
        soc_pct = 0.0 if self.max_battery <= 0 else (self.battery / self.max_battery * 100.0)
        loc_text = f"网格{self.loc}" if isinstance(self.loc, int) else f"坐标{self.loc}"
        return f"[车{self.id:02d} | SOC {soc_pct:.0f}% | 状态 {self.status} | 位置 {loc_text}]"
