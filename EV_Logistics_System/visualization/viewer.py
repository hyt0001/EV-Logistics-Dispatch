import matplotlib.pyplot as plt
import matplotlib.patches as patches

class SimulationViewer:
    def __init__(self, simulation):
        self.sim = simulation
        self.fig, self.ax = plt.subplots(figsize=(12, 12))
        plt.ion()
        
    def draw(self):
        self.ax.clear()
        
        # 1. 绘制地图边 (道路) - 加粗显示
        for u, v, data in self.sim.graph.G.edges(data=True):
            u_pos = self.sim.graph.nodes[u]['pos']
            v_pos = self.sim.graph.nodes[v]['pos']
            self.ax.plot([u_pos[0], v_pos[0]], [u_pos[1], v_pos[1]], 
                        'gray', alpha=0.3, linewidth=2)
                
        # 2. 绘制节点 - 显示节点编号
        for node_id, node_data in self.sim.graph.nodes.items():
            if node_data.get('type') != 'station':
                pos = node_data['pos']
                self.ax.scatter(pos[0], pos[1], c='lightgray', s=300, 
                              marker='o', edgecolors='black', linewidths=2, zorder=5)
                # 显示节点编号
                self.ax.text(pos[0], pos[1], str(node_id), 
                           fontsize=10, ha='center', va='center', weight='bold')
        
        # 充电站
        for s in self.sim.stations:
            pos = self.sim.graph.nodes[s.loc]['pos']
            self.ax.scatter(pos[0], pos[1], c='orange', s=400, marker='P', 
                          edgecolors='red', linewidths=3, label='Charging Station', zorder=10)
            self.ax.text(pos[0], pos[1]-8, f'Station {s.id}\nQ:{len(s.queue)}', 
                        fontsize=9, ha='center', weight='bold',
                        bbox=dict(boxstyle='round', facecolor='yellow', alpha=0.7))
        
        # 3. 绘制待处理任务
        for task in self.sim.pending_tasks:
            pickup_pos = self.sim.graph.nodes[task.location]['pos']
            delivery_pos = self.sim.graph.nodes[task.delivery_node_id]['pos']
            
            # 取货点（绿色星星）
            self.ax.scatter(pickup_pos[0], pickup_pos[1], c='green', s=250, 
                          marker='*', edgecolors='darkgreen', linewidths=2, zorder=8)
            self.ax.text(pickup_pos[0], pickup_pos[1]+6, f'T{task.id}↓', 
                        fontsize=8, ha='center', color='green', weight='bold')
            
            # 送货点（红色圆圈）
            self.ax.scatter(delivery_pos[0], delivery_pos[1], c='red', s=150, 
                          marker='o', edgecolors='darkred', linewidths=2, alpha=0.6, zorder=8)
            
        # 4. 绘制车辆
        for v in self.sim.vehicles:
            # 计算车辆真实位置（在边上的插值）
            if v.target_node is not None and v.distance_to_target > 0:
                # 车辆正在从 v.loc 移动到 v.target_node
                curr_pos = self.sim.graph.nodes[v.loc]['pos']
                target_pos = self.sim.graph.nodes[v.target_node]['pos']
                
                # 使用欧氏距离计算可视化插值（而不是图距离）
                import math
                visual_dist = math.sqrt((target_pos[0] - curr_pos[0])**2 + (target_pos[1] - curr_pos[1])**2)
                
                if visual_dist > 0:
                    # 计算进度：已经走了多少比例
                    graph_dist = self.sim.graph.get_distance(v.loc, v.target_node)
                    if graph_dist > 0:
                        progress = 1.0 - (v.distance_to_target / graph_dist)
                        progress = max(0, min(1, progress))  # 限制在[0,1]
                    else:
                        progress = 0
                    
                    # 线性插值计算当前坐标
                    actual_x = curr_pos[0] + (target_pos[0] - curr_pos[0]) * progress
                    actual_y = curr_pos[1] + (target_pos[1] - curr_pos[1]) * progress
                    pos = (actual_x, actual_y)
                else:
                    pos = curr_pos
            else:
                # 车辆在节点上
                pos = self.sim.graph.nodes[v.loc]['pos']
            
            # 根据状态设置颜色
            color = 'blue'
            if v.status == "CHARGING": 
                color = 'yellow'
            elif v.status == "WAITING": 
                color = 'orange'
            elif v.status == "IDLE":
                color = 'lightblue'
            
            # 绘制车辆
            self.ax.scatter(pos[0], pos[1], c=color, s=200, marker='s', 
                          edgecolors='black', linewidths=3, zorder=15)
            
            # 显示车辆信息
            battery_pct = int((v.battery / v.max_battery) * 100)
            status_short = v.status[:6]  # 缩短状态文本
            self.ax.text(pos[0], pos[1]+6, f"V{v.id}:{battery_pct}%\n{status_short}", 
                        fontsize=9, ha='center', weight='bold',
                        bbox=dict(boxstyle='round,pad=0.4', facecolor='white', alpha=0.8))
            
            # 绘制完整规划路径（蓝色实线，加粗）
            if v.path and len(v.path) > 0:
                # 构建完整路径
                path_nodes = [v.loc]
                if v.target_node is not None:
                    path_nodes.append(v.target_node)
                path_nodes.extend(v.path)
                
                path_points = [self.sim.graph.nodes[n]['pos'] for n in path_nodes]
                if len(path_points) > 1:
                    px, py = zip(*path_points)
                    # 用粗实线显示规划路径
                    self.ax.plot(px, py, 'b-', alpha=0.7, linewidth=4, 
                               label='Vehicle Path' if 'Vehicle Path' not in self.get_labels() else "")
                    
                    # 在路径上标注节点顺序
                    for i, (x, y) in enumerate(path_points):
                        if i > 0:  # 跳过起点
                            self.ax.text(x+2, y+2, str(i), fontsize=8, 
                                       color='blue', weight='bold',
                                       bbox=dict(boxstyle='circle', facecolor='white', alpha=0.7))

        # 标题信息
        title = f"⏱ Time: {self.sim.time} | 🏆 Score: {self.sim.total_score:.1f}\n"
        title += f"📋 Pending: {len(self.sim.pending_tasks)} | 🚚 Active: {len(self.sim.active_tasks)} | ✅ Completed: {len(self.sim.completed_tasks)}"
        self.ax.set_title(title, fontsize=13, weight='bold', pad=20)
        
        self.ax.set_xlim(-10, 110)
        self.ax.set_ylim(-10, 110)
        self.ax.set_aspect('equal')
        self.ax.grid(True, alpha=0.2)
        self.ax.legend(loc='upper right', fontsize=10)
        
        plt.draw()
        plt.pause(0.1)  # 增加暂停时间，让动画更流畅

    def get_labels(self):
        handles, labels = self.ax.get_legend_handles_labels()
        return labels
