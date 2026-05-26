"""
充电站类（ChargingStation）。

职责
----
1) 管理充电桩资源与排队队列。
2) 按步长为车辆充电，并在充满时释放桩位。
3) 与 Vehicle 状态机对齐：排队/充电统一标记为 CHARGING。
"""

from __future__ import annotations

from collections import deque
from typing import Deque, Optional

from utils.logger_system import ensure

from .vehicle import Vehicle


class ChargingStation:
    """
    充电站实体。

    参数
    ----
    station_id:
        充电站 ID。
    loc:
        充电站位置（grid_id 或 (x, y)）。
    num_plugs / capacity:
        充电桩数量（二选一，需显式传入）。
    charge_speed / charging_speed:
        充电速度（SOC/步，二选一，需显式传入）。
    """

    def __init__(
        self,
        station_id: int,
        loc,
        num_plugs: Optional[int] = None,
        charge_speed: Optional[float] = None,
        *,
        capacity: Optional[int] = None,
        charging_speed: Optional[float] = None,
    ) -> None:
        if num_plugs is None:
            num_plugs = capacity
        if charge_speed is None:
            charge_speed = charging_speed

        ensure(num_plugs is not None, "必须显式提供 num_plugs 或 capacity")
        ensure(charge_speed is not None, "必须显式提供 charge_speed 或 charging_speed")
        ensure(int(num_plugs) > 0, "num_plugs 必须为正整数", num_plugs=num_plugs)
        ensure(float(charge_speed) > 0, "charge_speed 必须为正数", charge_speed=charge_speed)

        self.id = int(station_id)
        self.loc = loc
        self.num_plugs = int(num_plugs)
        self.charge_speed = float(charge_speed)
        self.queue: Deque[Vehicle] = deque()
        self.charging_vehicles: list[Vehicle] = []

    # Phase 1: 基础能力 ---------------------------------------------------
    def has_spot(self) -> bool:
        """
        是否还有空闲充电桩。
        """
        return len(self.charging_vehicles) < self.num_plugs

    def join_queue(self, vehicle: Vehicle) -> None:
        """
        加入排队队列（排队与充电统一标记为 CHARGING）。
        """
        if vehicle in self.queue or vehicle in self.charging_vehicles:
            return
        self.queue.append(vehicle)
        vehicle.status = Vehicle.STATUS_CHARGING

    def start_charging(self, vehicle: Vehicle) -> None:
        """
        进入充电桩开始充电。
        """
        if vehicle in self.charging_vehicles:
            return
        if vehicle in self.queue:
            try:
                self.queue.remove(vehicle)
            except ValueError:
                pass
        self.charging_vehicles.append(vehicle)
        vehicle.status = Vehicle.STATUS_CHARGING

    def process_queue(self) -> None:
        """
        若有空位，从队列中叫号进入充电。
        """
        while self.queue and self.has_spot():
            next_v = self.queue.popleft()
            self.start_charging(next_v)

    # Phase 2: 时间步推进 -------------------------------------------------
    def step(self, dt: int) -> None:
        """
        环境每经过一个 dt，更新站内车辆电量并处理排队逻辑。
        """
        ensure(dt >= 0, "dt 不能为负数", dt=dt)

        # 1) 为正在充电的车辆充电
        for v in self.charging_vehicles[:]:
            v.charge(self.charge_speed * dt)
            if v.battery >= v.max_battery:
                if v in self.charging_vehicles:
                    self.charging_vehicles.remove(v)
                v.status = Vehicle.STATUS_IDLE

        # 2) 若有空位，从队列中补入
        self.process_queue()

    # Phase 3: 调试输出 ---------------------------------------------------
    def __repr__(self) -> str:
        """
        示例: [站02 | 位置 网格1 | 桩位 2 | 充电中 1 | 排队 3]
        """
        loc_text = f"网格{self.loc}" if isinstance(self.loc, int) else f"坐标{self.loc}"
        return (
            f"[站{self.id:02d} | 位置 {loc_text} | 桩位 {self.num_plugs} | "
            f"充电中 {len(self.charging_vehicles)} | 排队 {len(self.queue)}]"
        )

