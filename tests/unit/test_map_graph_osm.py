"""
测试 Graph.load_from_graphml 与 reset_node_types。
"""

import networkx as nx

from EV_Logistics_System.core.map_graph import Graph


def test_load_from_graphml_and_reset(tmp_path):
    """加载 graphml 后坐标归一化且节点类型可重置。"""
    g = nx.Graph()
    g.add_node("a", x=0.0, y=0.0)
    g.add_node("b", x=10.0, y=0.0)
    g.add_edge("a", "b", length=10.0)

    path = tmp_path / "mini.graphml"
    nx.write_graphml(g, path)

    graph = Graph()
    node_ids = graph.load_from_graphml(str(path), map_width=100.0, map_height=100.0)

    assert len(node_ids) == 2
    for node_id in node_ids:
        x, y = graph.nodes[node_id]["pos"]
        assert 0.0 <= x <= 100.0
        assert 0.0 <= y <= 100.0

    for node_id in node_ids:
        graph.nodes[node_id]["type"] = "station"
    graph.reset_node_types()
    for node_id in node_ids:
        assert graph.nodes[node_id]["type"] == "intersection"
