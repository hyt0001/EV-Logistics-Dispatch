"""
地图与路由计算模块：MapManager。

核心职责
--------
1) 将连续的米制坐标 (x, y) 离散到网格（Grid ID）。
2) 支持 loc_a/loc_b 为 Grid ID(int) 或坐标 (x, y) 的距离查询。
3) 基于 OSM 导出的 `university_city_map.graphml` 进行最短路距离与路径计算；
   若 graphml 不可用，则使用欧氏距离兜底。
4) 根据仿真步数 time_step 估计平均速度，从而计算 ETA（单位：步）。

约定
----
- 坐标系：米制坐标，范围 [0, MAP_WIDTH] × [0, MAP_HEIGHT]。
- ETA 单位：仿真步（distance / speed_m_per_step）。
"""

from __future__ import annotations

import math
import os
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

import networkx as nx

from utils.logger_system import ensure, log_exception, log_msg

Coord2D = Tuple[float, float]
Loc = Union[int, Coord2D]


class MapManager:
    """
    地图与路由计算管理器。

    参数
    ----
    config:
        配置字典（或类似 Mapping）。
        必填字段：
        - map_width: 地图宽度（米）
        - map_height: 地图高度（米）
        - grid_size: 网格边长（米）

        可选字段（建议显式传入以避免隐式默认）：
        - graphml_path: graphml 文件路径；默认 "university_city_map.graphml"
        - use_graphml: 是否启用 graphml 最短路；默认 True（存在文件时）
        - steps_per_day: 一天对应的仿真步数；默认 288（等价 5 分钟/步）
        - speed_m_per_step_offpeak: 平峰速度（米/步）；默认 30
        - speed_m_per_step_peak: 高峰速度（米/步）；默认同平峰
        - peak_periods: 高峰时段 [(start_hour, end_hour), ...]；默认 [(7,9),(17,19)]
    """

    def __init__(self, config: Mapping[str, Any]):
        self.map_width = float(config.get("map_width"))
        self.map_height = float(config.get("map_height"))
        self.grid_size = float(config.get("grid_size"))

        ensure(self.map_width > 0, "map_width 必须为正数", map_width=self.map_width)
        ensure(self.map_height > 0, "map_height 必须为正数", map_height=self.map_height)
        ensure(self.grid_size > 0, "grid_size 必须为正数", grid_size=self.grid_size)

        self.n_cols = int(math.ceil(self.map_width / self.grid_size))
        self.n_rows = int(math.ceil(self.map_height / self.grid_size))
        self.num_grids = self.n_cols * self.n_rows

        self.steps_per_day = int(config.get("steps_per_day", 288))
        self.speed_m_per_step_offpeak = float(config.get("speed_m_per_step_offpeak", 30.0))
        self.speed_m_per_step_peak = float(
            config.get("speed_m_per_step_peak", self.speed_m_per_step_offpeak)
        )
        self.peak_periods: List[Tuple[float, float]] = list(
            config.get("peak_periods", [(7.0, 9.0), (17.0, 19.0)])
        )

        # graphml / shortest-path backend
        graphml_path = str(config.get("graphml_path", "university_city_map.graphml"))
        use_graphml = bool(config.get("use_graphml", True))
        self.graphml_path = graphml_path

        self._graph: Optional[nx.Graph] = None
        self._node_pos: Dict[str, Coord2D] = {}

        self._init_backend(use_graphml=use_graphml)
        self._log_default_config_warnings(config)

    # Phase 1: 初始化与配置 -------------------------------------------------
    def _log_default_config_warnings(self, config: Mapping[str, Any]) -> None:
        missing: List[str] = []
        for key in (
            "steps_per_day",
            "speed_m_per_step_offpeak",
            "speed_m_per_step_peak",
            "peak_periods",
            "graphml_path",
        ):
            if key not in config:
                missing.append(key)
        if missing:
            log_msg(
                "WARNING",
                "MapManager 使用了部分默认配置（建议在 config 中显式传入）",
                missing=missing,
            )

    def _init_backend(self, *, use_graphml: bool) -> None:
        if not use_graphml:
            log_msg("INFO", "MapManager 使用欧氏距离模式（use_graphml=False）")
            return

        if not os.path.exists(self.graphml_path):
            log_msg(
                "WARNING",
                "未找到 graphml 文件，MapManager 将使用欧氏距离兜底",
                graphml_path=self.graphml_path,
            )
            return

        try:
            self._load_graphml(self.graphml_path)
            log_msg(
                "INFO",
                "MapManager 已加载 graphml 路网",
                graphml_path=self.graphml_path,
                num_nodes=len(self._node_pos),
                num_edges=int(self._graph.number_of_edges()) if self._graph else None,
            )
        except Exception as exc:
            log_exception("加载 graphml 失败，回退到欧氏距离模式", exc)
            self._graph = None
            self._node_pos = {}

    def _load_graphml(self, path: str) -> None:
        """
        读取 graphml，并将其转换为简单无向图（边权为长度 length，单位米）。

        说明
        ----
        osmnx 导出的 graphml 常为 MultiGraph，存在平行边；
        这里将平行边合并为最短长度，以简化最短路计算。
        """
        Gm = nx.read_graphml(path)

        # 抽取原始坐标（通常为 UTM 米制坐标），并归一化到 [0, map_width]×[0, map_height]
        xs: List[float] = []
        ys: List[float] = []
        for _, data in Gm.nodes(data=True):
            x = data.get("x")
            y = data.get("y")
            ensure(x is not None and y is not None, "graphml 节点缺少 x/y 属性")
            xs.append(float(x))
            ys.append(float(y))

        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        dx = max(max_x - min_x, 1e-9)
        dy = max(max_y - min_y, 1e-9)

        def norm(x: float, y: float) -> Coord2D:
            nx_ = (x - min_x) / dx * self.map_width
            ny_ = (y - min_y) / dy * self.map_height
            return (float(nx_), float(ny_))

        H = nx.Graph()
        node_pos: Dict[str, Coord2D] = {}

        for n, data in Gm.nodes(data=True):
            x = float(data["x"])
            y = float(data["y"])
            node_pos[str(n)] = norm(x, y)
            H.add_node(str(n))

        # 合并平行边：保留最短 length
        if Gm.is_multigraph():
            edges_iter = Gm.edges(keys=True, data=True)
        else:
            edges_iter = ((u, v, None, d) for u, v, d in Gm.edges(data=True))

        for u, v, _k, data in edges_iter:
            su, sv = str(u), str(v)
            length = data.get("length")
            if length is None:
                # 极端情况下缺少 length，退化为两点欧氏距离
                x1, y1 = node_pos[su]
                x2, y2 = node_pos[sv]
                w = math.hypot(x1 - x2, y1 - y2)
            else:
                w = float(length)

            if H.has_edge(su, sv):
                if w < float(H.edges[su, sv]["length"]):
                    H.edges[su, sv]["length"] = w
            else:
                H.add_edge(su, sv, length=w)

        self._graph = H
        self._node_pos = node_pos

    # Phase 2: 网格映射 -----------------------------------------------------
    def get_grid_id(self, gps_location: Coord2D) -> int:
        """
        将米制坐标 (x, y) 映射到离散网格 ID。

        返回
        ----
        grid_id:
            0-based，按行优先：grid_id = row * n_cols + col
        """
        x, y = float(gps_location[0]), float(gps_location[1])

        # 边界裁剪：允许输入恰好等于上界
        x = min(max(x, 0.0), math.nextafter(self.map_width, 0.0))
        y = min(max(y, 0.0), math.nextafter(self.map_height, 0.0))

        col = int(x // self.grid_size)
        row = int(y // self.grid_size)

        col = min(max(col, 0), self.n_cols - 1)
        row = min(max(row, 0), self.n_rows - 1)

        return row * self.n_cols + col

    def grid_center(self, grid_id: int) -> Coord2D:
        """
        获取网格中心点坐标（米制）。
        """
        ensure(0 <= int(grid_id) < self.num_grids, "grid_id 越界", grid_id=grid_id)
        gid = int(grid_id)
        row = gid // self.n_cols
        col = gid % self.n_cols
        cx = (col + 0.5) * self.grid_size
        cy = (row + 0.5) * self.grid_size
        cx = min(cx, self.map_width)
        cy = min(cy, self.map_height)
        return (float(cx), float(cy))

    # Phase 3: 距离 / 路由 / ETA --------------------------------------------
    def get_distance(self, loc_a: Loc, loc_b: Loc) -> float:
        """
        查询两点（或两网格）间距离（米）。

        loc 支持：
        - int: grid_id
        - (x, y): 米制坐标
        """
        ax, ay = self._loc_to_coord(loc_a)
        bx, by = self._loc_to_coord(loc_b)

        if self._graph is None:
            return float(math.hypot(ax - bx, ay - by))

        na = self._nearest_node((ax, ay))
        nb = self._nearest_node((bx, by))
        if na is None or nb is None:
            return float(math.hypot(ax - bx, ay - by))

        return float(self._shortest_path_length(na, nb))

    def get_shortest_path_nodes(self, loc_a: Loc, loc_b: Loc) -> List[str]:
        """
        返回最短路径的节点序列（若 graphml 不可用则返回空列表）。
        """
        if self._graph is None:
            return []

        ax, ay = self._loc_to_coord(loc_a)
        bx, by = self._loc_to_coord(loc_b)
        na = self._nearest_node((ax, ay))
        nb = self._nearest_node((bx, by))
        if na is None or nb is None:
            return []
        try:
            return list(nx.dijkstra_path(self._graph, na, nb, weight="length"))
        except nx.NetworkXNoPath:
            return []

    def get_eta(self, loc_a: Loc, loc_b: Loc, time_step: int) -> float:
        """
        根据仿真步数 time_step 估计 ETA（单位：步）。
        """
        dist = self.get_distance(loc_a, loc_b)
        speed = self.get_avg_speed(time_step)
        ensure(speed > 0, "平均速度必须为正数", speed=speed)
        return float(dist / speed)

    def get_avg_speed(self, time_step: int) -> float:
        """
        根据仿真步数估计平均速度（米/步）。
        """
        step = int(time_step)
        ensure(self.steps_per_day > 0, "steps_per_day 必须为正数", steps_per_day=self.steps_per_day)
        hour = (step % self.steps_per_day) / self.steps_per_day * 24.0

        for start_h, end_h in self.peak_periods:
            if float(start_h) <= hour < float(end_h):
                return float(self.speed_m_per_step_peak)
        return float(self.speed_m_per_step_offpeak)

    # Phase 4: 内部工具 -----------------------------------------------------
    def _loc_to_coord(self, loc: Loc) -> Coord2D:
        if isinstance(loc, int):
            return self.grid_center(loc)
        if isinstance(loc, (tuple, list)) and len(loc) == 2:
            return (float(loc[0]), float(loc[1]))
        raise TypeError(f"不支持的 loc 类型: {type(loc)}，必须为 int 或 (x,y)")

    def _nearest_node(self, coord: Coord2D) -> Optional[str]:
        if not self._node_pos:
            return None
        x, y = float(coord[0]), float(coord[1])
        best_node: Optional[str] = None
        best_d2 = float("inf")
        # 节点规模约千级，线性扫描即可（MVP）
        for n, (nx_, ny_) in self._node_pos.items():
            dx = nx_ - x
            dy = ny_ - y
            d2 = dx * dx + dy * dy
            if d2 < best_d2:
                best_d2 = d2
                best_node = n
        return best_node

    @lru_cache(maxsize=200_000)
    def _shortest_path_length(self, node_a: str, node_b: str) -> float:
        if self._graph is None:
            return float("inf")
        if node_a == node_b:
            return 0.0
        try:
            return float(nx.shortest_path_length(self._graph, node_a, node_b, weight="length"))
        except nx.NetworkXNoPath:
            return float("inf")

