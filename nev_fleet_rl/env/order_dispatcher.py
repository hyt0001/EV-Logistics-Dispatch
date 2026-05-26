"""
底层派单逻辑（OrderDispatcher）。

职责
----
1) 将 RL 的宏观动作（区域权重向量）转为车辆-订单的微观匹配。
2) 过滤可用车辆（IDLE 且 SOC > 阈值）。
3) 构建代价矩阵：距离成本 + 宏观权重偏好。
4) 使用匈牙利算法匹配；若不可用则回退为贪心匹配。
"""

from __future__ import annotations

from typing import Dict, List, Mapping, Optional, Sequence

import math

from utils.logger_system import ensure, log_msg

from .map_manager import MapManager
from .vehicle import Vehicle

try:
    import scipy.optimize as opt
    _HAS_SCIPY = True
except Exception:
    _HAS_SCIPY = False


class OrderDispatcher:
    """
    底层派单调度器。

    参数
    ----
    map_manager:
        用于距离与网格映射。
    soc_min:
        可用车辆 SOC 下限比例（默认 0.15）。
    use_hungarian:
        是否优先使用匈牙利算法（默认 True）。
    """

    def __init__(self, map_manager: MapManager, soc_min: float = 0.15, use_hungarian: bool = True) -> None:
        ensure(soc_min >= 0, "soc_min 不能为负数", soc_min=soc_min)
        self.map_manager = map_manager
        self.soc_min = float(soc_min)
        self.use_hungarian = bool(use_hungarian)

    def dispatch(self, macro_action: Optional[Sequence[float]], vehicles: Sequence[Vehicle], orders: Sequence) -> Dict[int, object]:
        """
        根据 RL action 指导派单。

        参数
        ----
        macro_action:
            区域权重向量（长度=网格数）。可为 None，表示不使用宏观偏好。
        vehicles:
            车辆列表。
        orders:
            订单列表（沿用 EV_Logistics_System/core/entities.py::Task）。
        """
        assignments: Dict[int, object] = {}
        if not vehicles or not orders:
            return assignments

        available_vehicles = [v for v in vehicles if self._is_available(v)]
        if not available_vehicles:
            return assignments

        cost_matrix = self._build_cost_matrix(available_vehicles, orders, macro_action)
        if not cost_matrix:
            return assignments

        if self.use_hungarian and _HAS_SCIPY:
            row_ind, col_ind = opt.linear_sum_assignment(cost_matrix)
            for i, j in zip(row_ind, col_ind):
                if i < len(available_vehicles) and j < len(orders):
                    assignments[available_vehicles[i].id] = orders[j]
        else:
            if self.use_hungarian and not _HAS_SCIPY:
                log_msg("WARNING", "scipy 不可用，已回退到贪心派单")
            assignments = self._greedy_match(available_vehicles, orders, cost_matrix)

        return assignments

    # Phase 1: 过滤规则 ---------------------------------------------------
    def _is_available(self, v: Vehicle) -> bool:
        if v.status != Vehicle.STATUS_IDLE:
            return False
        if v.max_battery <= 0:
            return False
        soc_ratio = v.battery / v.max_battery
        return soc_ratio > self.soc_min

    # Phase 2: 代价矩阵 ---------------------------------------------------
    def _build_cost_matrix(
        self,
        vehicles: Sequence[Vehicle],
        orders: Sequence,
        macro_action: Optional[Sequence[float]],
    ) -> List[List[float]]:
        """
        构建车辆-订单代价矩阵。

        成本定义
        --------
        cost = distance / (1 + w)
        其中 w 为宏观权重（越大越偏好）。
        """
        n_v = len(vehicles)
        n_o = len(orders)
        if n_v == 0 or n_o == 0:
            return []

        if macro_action is not None:
            ensure(len(macro_action) == self.map_manager.num_grids, "macro_action 长度必须等于网格数")

        matrix: List[List[float]] = []
        current_time = float(getattr(self.map_manager, "current_time", 0.0))
        for v in vehicles:
            row: List[float] = []
            for order in orders:
                order_loc = getattr(order, "location", None)
                if order_loc is None:
                    # fallback: 若无 location 字段，使用 delivery_node_id
                    order_loc = getattr(order, "delivery_node_id", None)

                dist = self.map_manager.get_distance(v.loc, order_loc)
                weight = 0.0
                if macro_action is not None:
                    grid_id = self._loc_to_grid_id(order_loc)
                    weight = float(macro_action[grid_id])
                # deadline 加权：越接近截止时间，成本越低（更优先）
                urgency = 0.0
                deadline = getattr(order, "deadline", None)
                if deadline is not None:
                    time_left = max(1.0, float(deadline) - current_time)
                    urgency = 1.0 / time_left
                cost = dist / (1.0 + max(0.0, weight) + urgency)
                row.append(float(cost))
            matrix.append(row)

        return matrix

    def _loc_to_grid_id(self, loc) -> int:
        if isinstance(loc, int):
            return loc
        return int(self.map_manager.get_grid_id(loc))

    # Phase 3: 贪心匹配 ---------------------------------------------------
    def _greedy_match(
        self,
        vehicles: Sequence[Vehicle],
        orders: Sequence,
        cost_matrix: List[List[float]],
    ) -> Dict[int, object]:
        assignments: Dict[int, object] = {}
        if not vehicles or not orders:
            return assignments

        remaining_orders = set(range(len(orders)))
        for i, v in enumerate(vehicles):
            if not remaining_orders:
                break
            # 选择当前车辆的最小成本订单
            best_j = None
            best_cost = math.inf
            for j in remaining_orders:
                c = cost_matrix[i][j]
                if c < best_cost:
                    best_cost = c
                    best_j = j
            if best_j is not None:
                assignments[v.id] = orders[best_j]
                remaining_orders.remove(best_j)
        return assignments
