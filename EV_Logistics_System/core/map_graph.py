import networkx as nx
import random
import math

class Graph:
    def __init__(self):
        self.G = nx.Graph()
        self.nodes = {} 
        self.edges = {} 
        self._default_node_type = "intersection"
        self.map_width = 0.0
        self.map_height = 0.0

    def add_node(self, node_id, x, y, node_type="intersection"):
        self.G.add_node(node_id, pos=(x, y), type=node_type)
        self.nodes[node_id] = self.G.nodes[node_id]
        self.nodes[node_id]['id'] = node_id

    def add_edge(self, u, v, weight, travel_time=1.0):
        self.G.add_edge(u, v, weight=weight, travel_time=travel_time)
        if u not in self.edges: self.edges[u] = {}
        if v not in self.edges: self.edges[v] = {}
        self.edges[u][v] = weight
        self.edges[v][u] = weight

    def get_distance(self, u, v):
        try:
            return nx.shortest_path_length(self.G, u, v, weight='weight')
        except nx.NetworkXNoPath:
            return float('inf')

    def get_shortest_path(self, start_id, end_id):
        try:
            path = nx.dijkstra_path(self.G, start_id, end_id, weight='weight')
            dist = nx.dijkstra_path_length(self.G, start_id, end_id, weight='weight')
            return path, dist
        except nx.NetworkXNoPath:
            return [], float('inf')

    def generate_random_map(self, num_nodes, width, height, connection_radius):
        self.G.clear()
        self.nodes = {}
        self.edges = {}
        self.map_width = float(width)
        self.map_height = float(height)
        
        for i in range(num_nodes):
            x = random.uniform(0, width)
            y = random.uniform(0, height)
            self.add_node(i, x, y, "depot" if i==0 else "intersection")

        for i in range(num_nodes):
            for j in range(i + 1, num_nodes):
                pos_i = self.nodes[i]['pos']
                pos_j = self.nodes[j]['pos']
                dist = math.sqrt((pos_i[0]-pos_j[0])**2 + (pos_i[1]-pos_j[1])**2)
                
                if dist <= connection_radius:
                    self.add_edge(i, j, weight=dist, travel_time=dist/2.0)
        
        if not nx.is_connected(self.G):
            components = list(nx.connected_components(self.G))
            for k in range(len(components) - 1):
                u = list(components[k])[0]
                v = list(components[k+1])[0]
                pos_u = self.nodes[u]['pos']
                pos_v = self.nodes[v]['pos']
                dist = math.sqrt((pos_u[0]-pos_v[0])**2 + (pos_u[1]-pos_v[1])**2)
                self.add_edge(u, v, weight=dist, travel_time=dist/2.0)

    def load_from_graphml(self, graphml_path, map_width, map_height):
        """
        加载 OSM GraphML 路网并归一化到指定地图边界。
        参数
        ----
        graphml_path: str
            graphml 文件路径
        map_width/map_height: float
            目标坐标范围（米制）
        返回
        ----
        node_ids: list
            节点 ID 列表
        """
        self.G.clear()
        self.nodes = {}
        self.edges = {}
        self.map_width = float(map_width)
        self.map_height = float(map_height)

        raw = nx.read_graphml(graphml_path)
        # 统一为无向图，避免重复方向边
        if isinstance(raw, (nx.MultiDiGraph, nx.MultiGraph, nx.DiGraph)):
            raw = nx.Graph(raw)

        xs = []
        ys = []
        for _, data in raw.nodes(data=True):
            x = data.get("x", data.get("lon", None))
            y = data.get("y", data.get("lat", None))
            if x is None or y is None:
                continue
            xs.append(float(x))
            ys.append(float(y))

        if not xs or not ys:
            return []

        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        range_x = max(max_x - min_x, 1e-6)
        range_y = max(max_y - min_y, 1e-6)

        # Phase 1: 加载节点并归一化坐标
        for node_id, data in raw.nodes(data=True):
            x = data.get("x", data.get("lon", None))
            y = data.get("y", data.get("lat", None))
            if x is None or y is None:
                continue
            x = (float(x) - min_x) / range_x * map_width
            y = (float(y) - min_y) / range_y * map_height
            self.add_node(node_id, x, y, self._default_node_type)

        # Phase 2: 加载边并补全权重
        for u, v, data in raw.edges(data=True):
            if u not in self.nodes or v not in self.nodes:
                continue
            length = data.get("length", None)
            if length is None:
                pos_u = self.nodes[u]["pos"]
                pos_v = self.nodes[v]["pos"]
                length = math.sqrt((pos_u[0]-pos_v[0])**2 + (pos_u[1]-pos_v[1])**2)
            length = float(length)
            if u in self.edges and v in self.edges[u]:
                if self.edges[u][v] <= length:
                    continue
            self.add_edge(u, v, weight=length, travel_time=length/2.0)

        return list(self.nodes.keys())

    def reset_node_types(self):
        """
        重置节点类型为默认值（用于每回合重新标注充电站）。
        """
        for node_id in self.nodes:
            self.nodes[node_id]["type"] = self._default_node_type
