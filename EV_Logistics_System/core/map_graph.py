import networkx as nx
import random
import math

class Graph:
    def __init__(self):
        self.G = nx.Graph()
        self.nodes = {} 
        self.edges = {} 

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
