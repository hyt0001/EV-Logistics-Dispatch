import osmnx as ox
import networkx as nx
import matplotlib.pyplot as plt
import os
import pickle

def get_university_city_map(save_path='university_city_map.graphml', force_download=False):
    """
    下载并处理广州大学城地图数据
    
    Args:
        save_path: 保存地图数据的文件路径
        force_download: 是否强制重新下载（即使文件已存在）
    
    Returns:
        处理后的 NetworkX 图对象
    """
    # 如果文件已存在且不强制下载，则直接加载
    if os.path.exists(save_path) and not force_download:
        print(f"从本地加载地图数据: {save_path}")
        try:
            G = ox.load_graphml(save_path)
            print(f"地图加载完成！节点数: {len(G.nodes)}, 边数: {len(G.edges)}")
            return G
        except Exception as e:
            print(f"加载失败，将重新下载: {e}")
    
    print("正在下载广州大学城地图数据...")
    
    try:
        # 1. 设定中心点（广州大学城中心体育场附近）
        point = (23.0508, 113.3930) 
        
        # 2. 下载路网
        # dist=3500 表示半径 3.5 公里，刚好覆盖整个小谷围岛
        # network_type='drive' 只下载行车道路
        print("正在从 OpenStreetMap 下载路网数据...")
        G = ox.graph_from_point(point, dist=3500, network_type='drive')
        
        # 3. 简化与投影
        print("正在投影和简化地图...")
        # 投影到 UTM 坐标系（为了计算准确的米距离，而不是经纬度）
        G_proj = ox.project_graph(G)
        # 简化：去除中间冗余点，只保留交叉路口
        # 注意：如果图已经简化过，会跳过这一步
        try:
            G_simp = ox.simplify_graph(G_proj)
        except ox._errors.GraphSimplificationError:
            print("图已经简化过，跳过简化步骤")
            G_simp = G_proj
        
        # 4. 转换为无向图（物流调度通常假设道路双向可达，简化计算）
        # 如果你想保留单行道逻辑，请跳过这一步，但难度会增加
        print("正在转换为无向图...")
        G_undirected = G_simp.to_undirected()
        
        # 5. 保存地图数据
        print(f"正在保存地图数据到: {save_path}")
        ox.save_graphml(G_undirected, save_path)
        
        print(f"地图下载完成！节点数: {len(G_undirected.nodes)}, 边数: {len(G_undirected.edges)}")
        return G_undirected
        
    except Exception as e:
        print(f"下载地图时出错: {e}")
        print("请检查网络连接和 osmnx 库是否正确安装")
        raise

if __name__ == "__main__":
    # 执行获取
    G = get_university_city_map()
    
    # 可视化检查（这一步能生成非常漂亮的图，可以直接放进大作业报告）
    print("正在生成可视化图表...")
    try:
        fig, ax = ox.plot_graph(G, node_size=5, node_color='r', edge_color='w', bgcolor='k', show=False)
        plt.title("Guangzhou Higher Education Mega Center Map")
        plt.tight_layout()
        plt.savefig('university_city_map.png', dpi=300, bbox_inches='tight')
        print("地图可视化已保存为: university_city_map.png")
        plt.show()
    except Exception as e:
        print(f"可视化时出错: {e}")
        print("地图数据已成功下载，但可视化失败")