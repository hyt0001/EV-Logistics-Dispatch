import pygame
import math
import sys

class PygameViewer:
    def __init__(self, simulation, width=1200, height=1000):
        pygame.init()
        self.sim = simulation
        self.width = width
        self.height = height
        self.screen = pygame.display.set_mode((width, height))
        pygame.display.set_caption("EV Fleet Dispatch - Nearest Task First")
        
        self.clock = pygame.time.Clock()
        self.fps = 30
        
        # Colors
        self.BLACK = (0, 0, 0)
        self.WHITE = (255, 255, 255)
        self.GRAY = (200, 200, 200)
        self.LIGHT_GRAY = (230, 230, 230)
        self.DARK_GRAY = (100, 100, 100)
        self.RED = (255, 50, 50)
        self.GREEN = (50, 200, 50)
        self.BLUE = (50, 100, 255)
        self.YELLOW = (255, 220, 0)
        self.ORANGE = (255, 140, 0)
        self.PURPLE = (150, 50, 200)
        
        # Fonts
        self.font_large = pygame.font.Font(None, 36)
        self.font_medium = pygame.font.Font(None, 24)
        self.font_small = pygame.font.Font(None, 18)
        
        # Map area
        from EV_Logistics_System import config
        self.world_width = config.MAP_WIDTH
        self.world_height = config.MAP_HEIGHT
        
        self.map_padding = 100
        self.map_width = width - 2 * self.map_padding
        self.map_height = height - 200  # 留出底部状态栏
        
        # Stats history
        self.completed_tasks_history = []
        self.score_history = []
        
    def world_to_screen(self, x, y):
        """Map world coords to screen coords"""
        screen_x = self.map_padding + (x / self.world_width) * self.map_width
        screen_y = self.map_padding + (y / self.world_height) * self.map_height
        return int(screen_x), int(screen_y)
    
    def draw(self):
        """Main draw loop"""
        # 处理事件
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE or event.key == pygame.K_q:
                    return False
        
        # 清屏
        self.screen.fill(self.WHITE)
        
        # 绘制各个元素
        self._draw_background()
        self._draw_edges()
        self._draw_nodes()
        self._draw_tasks()
        self._draw_vehicles()
        self._draw_status_bar()
        self._draw_legend()
        
        # 更新显示
        pygame.display.flip()
        self.clock.tick(self.fps)
        
        return True
    
    def _draw_background(self):
        """Draw background grid"""
        # 绘制地图边框
        map_rect = pygame.Rect(self.map_padding - 5, self.map_padding - 5, 
                               self.map_width + 10, self.map_height + 10)
        pygame.draw.rect(self.screen, self.DARK_GRAY, map_rect, 3)
        
        # 绘制网格
        grid_size = 50
        # Adapt grid steps based on world size
        step = 20 if self.world_width <= 200 else 100
        
        for i in range(0, int(self.world_width) + 1, step):
            x, y = self.world_to_screen(i, 0)
            x2, y2 = self.world_to_screen(i, self.world_height)
            pygame.draw.line(self.screen, self.LIGHT_GRAY, (x, y), (x2, y2), 1)
            
        for i in range(0, int(self.world_height) + 1, step):
            x, y = self.world_to_screen(0, i)
            x2, y2 = self.world_to_screen(self.world_width, i)
            pygame.draw.line(self.screen, self.LIGHT_GRAY, (x, y), (x2, y2), 1)
    
    def _draw_edges(self):
        """Draw road network"""
        road_color = (140, 140, 140)  # darker to be visible under blue paths
        for u, v in self.sim.graph.G.edges():
            u_pos = self.sim.graph.nodes[u]['pos']
            v_pos = self.sim.graph.nodes[v]['pos']
            
            u_screen = self.world_to_screen(u_pos[0], u_pos[1])
            v_screen = self.world_to_screen(v_pos[0], v_pos[1])
            
            pygame.draw.line(self.screen, road_color, u_screen, v_screen, 3)
    
    def _draw_nodes(self):
        """Draw nodes and stations"""
        # 绘制普通节点
        for node_id, node_data in self.sim.graph.nodes.items():
            pos = node_data['pos']
            screen_pos = self.world_to_screen(pos[0], pos[1])
            
            if node_data.get('type') == 'station':
                # Charging station
                pygame.draw.circle(self.screen, self.ORANGE, screen_pos, 20)
                pygame.draw.circle(self.screen, self.RED, screen_pos, 20, 3)
                
                # Station info
                for station in self.sim.stations:
                    if station.loc == node_id:
                        text = self.font_small.render(f"S{station.id} Q:{len(station.queue)}", 
                                                      True, self.BLACK)
                        self.screen.blit(text, (screen_pos[0] - 20, screen_pos[1] + 25))
            else:
                # Normal node
                pygame.draw.circle(self.screen, self.LIGHT_GRAY, screen_pos, 8)
                pygame.draw.circle(self.screen, self.DARK_GRAY, screen_pos, 8, 2)
                
                # Node id
                text = self.font_small.render(str(node_id), True, self.BLACK)
                text_rect = text.get_rect(center=screen_pos)
                self.screen.blit(text, text_rect)
    
    def _draw_tasks(self):
        """Draw pending tasks"""
        for task in self.sim.pending_tasks:
            # Pickup
            pickup_pos = self.sim.graph.nodes[task.location]['pos']
            pickup_screen = self.world_to_screen(pickup_pos[0], pickup_pos[1])
            self._draw_star(pickup_screen, 15, self.GREEN, self.BLACK)
            
            # Task id
            text = self.font_small.render(f"T{task.id}", True, self.GREEN)
            self.screen.blit(text, (pickup_screen[0] + 15, pickup_screen[1] - 10))
            
            # Delivery
            delivery_pos = self.sim.graph.nodes[task.delivery_node_id]['pos']
            delivery_screen = self.world_to_screen(delivery_pos[0], delivery_pos[1])
            pygame.draw.circle(self.screen, self.RED, delivery_screen, 12, 3)
    
    def _draw_vehicles(self):
        """Draw vehicles"""
        for v in self.sim.vehicles:
            # Vehicle position (with interpolation)
            if v.target_node is not None and v.distance_to_target > 0:
                curr_pos = self.sim.graph.nodes[v.loc]['pos']
                target_pos = self.sim.graph.nodes[v.target_node]['pos']
                
                # Progress along edge
                graph_dist = self.sim.graph.get_distance(v.loc, v.target_node)
                if graph_dist > 0:
                    progress = 1.0 - (v.distance_to_target / graph_dist)
                    progress = max(0, min(1, progress))
                    
                    # Interpolate
                    x = curr_pos[0] + (target_pos[0] - curr_pos[0]) * progress
                    y = curr_pos[1] + (target_pos[1] - curr_pos[1]) * progress
                    pos = (x, y)
                else:
                    pos = curr_pos
            else:
                pos = self.sim.graph.nodes[v.loc]['pos']
            
            screen_pos = self.world_to_screen(pos[0], pos[1])
            
            # Draw planned path strictly along graph nodes (include current interpolated position)
            path_points = []
            path_points.append(pos)  # current interpolated position
            if getattr(v, "visual_path", None):
                for node_id in v.visual_path:
                    node_pos = self.sim.graph.nodes[node_id]['pos']
                    path_points.append(node_pos)
            else:
                if v.target_node is not None:
                    node_pos = self.sim.graph.nodes[v.target_node]['pos']
                    path_points.append(node_pos)
                if v.path:
                    for node_id in v.path:
                        node_pos = self.sim.graph.nodes[node_id]['pos']
                        path_points.append(node_pos)

            if len(path_points) > 1:
                for i in range(len(path_points) - 1):
                    s1 = self.world_to_screen(path_points[i][0], path_points[i][1])
                    s2 = self.world_to_screen(path_points[i+1][0], path_points[i+1][1])
                    self._draw_dashed_line(s1, s2, self.BLUE, 3, 10)
            
            # Color by status
            if v.status == "CHARGING":
                color = self.YELLOW
            elif v.status == "WAITING":
                color = self.ORANGE
            elif v.status == "IDLE":
                color = self.PURPLE
            else:
                color = self.BLUE
            
            # Vehicle body
            rect = pygame.Rect(screen_pos[0] - 12, screen_pos[1] - 12, 24, 24)
            pygame.draw.rect(self.screen, color, rect)
            pygame.draw.rect(self.screen, self.BLACK, rect, 3)
            
            # Vehicle info
            battery_pct = int((v.battery / v.max_battery) * 100)
            text = self.font_small.render(f"V{v.id}:{battery_pct}%", True, self.BLACK)
            text_bg = pygame.Surface((text.get_width() + 6, text.get_height() + 4))
            text_bg.fill(self.WHITE)
            text_bg.set_alpha(200)
            self.screen.blit(text_bg, (screen_pos[0] - text.get_width()//2 - 3, 
                                       screen_pos[1] + 15))
            self.screen.blit(text, (screen_pos[0] - text.get_width()//2, 
                                   screen_pos[1] + 17))
    
    def _draw_status_bar(self):
        """Draw status bar"""
        bar_y = self.map_padding + self.map_height + 20
        
        # Background
        bar_rect = pygame.Rect(self.map_padding, bar_y, self.map_width, 140)
        pygame.draw.rect(self.screen, self.LIGHT_GRAY, bar_rect)
        pygame.draw.rect(self.screen, self.DARK_GRAY, bar_rect, 2)
        
        # Title
        title = self.font_large.render("[Nearest Task First] Live Status", True, self.BLACK)
        self.screen.blit(title, (self.map_padding + 10, bar_y + 10))
        
        # Stats (two rows)
        y_offset = bar_y + 50
        
        # Row 1
        info1 = f"⏱ Time: {self.sim.time}  |  🏆 Score: {self.sim.total_score:.1f}  |  🚚 Vehicles: {len(self.sim.vehicles)}"
        text1 = self.font_medium.render(info1, True, self.BLACK)
        self.screen.blit(text1, (self.map_padding + 20, y_offset))
        
        # Row 2
        info2 = f"📋 Pending: {len(self.sim.pending_tasks)}  |  🔄 In Progress: {len(self.sim.active_tasks)}  |  ✅ Completed: {len(self.sim.completed_tasks)}"
        text2 = self.font_medium.render(info2, True, self.BLACK)
        self.screen.blit(text2, (self.map_padding + 20, y_offset + 30))
        
        # Vehicle status counts
        idle = len([v for v in self.sim.vehicles if v.status == "IDLE"])
        moving = len([v for v in self.sim.vehicles if "MOVING" in v.status])
        charging = len([v for v in self.sim.vehicles if v.status in ["CHARGING", "WAITING"]])
        
        info3 = f"💤 Idle: {idle}  |  🚗 Driving: {moving}  |  ⚡ Charging: {charging}"
        text3 = self.font_medium.render(info3, True, self.BLACK)
        self.screen.blit(text3, (self.map_padding + 20, y_offset + 60))
    
    def _draw_legend(self):
        """Draw legend"""
        legend_x = self.width - 180
        legend_y = 20
        
        # Background
        legend_rect = pygame.Rect(legend_x - 10, legend_y - 10, 170, 200)
        pygame.draw.rect(self.screen, self.WHITE, legend_rect)
        pygame.draw.rect(self.screen, self.BLACK, legend_rect, 2)
        
        # Title
        title = self.font_medium.render("Legend", True, self.BLACK)
        self.screen.blit(title, (legend_x, legend_y))
        
        y = legend_y + 30
        
        # Legend items
        legends = [
            (self.GREEN, "■", "Pickup"),
            (self.RED, "○", "Delivery"),
            (self.BLUE, "■", "On Route"),
            (self.PURPLE, "■", "Idle"),
            (self.YELLOW, "■", "Charging"),
            (self.ORANGE, "●", "Station"),
        ]
        
        for color, symbol, label in legends:
            # 符号
            if symbol == "■":
                pygame.draw.rect(self.screen, color, (legend_x, y, 15, 15))
            elif symbol == "○":
                pygame.draw.circle(self.screen, color, (legend_x + 7, y + 7), 7, 2)
            elif symbol == "●":
                pygame.draw.circle(self.screen, color, (legend_x + 7, y + 7), 7)
            
            # 文字
            text = self.font_small.render(label, True, self.BLACK)
            self.screen.blit(text, (legend_x + 25, y))
            y += 25
    
    def _draw_star(self, center, size, fill_color, border_color):
        """绘制五角星"""
        points = []
        for i in range(5):
            angle = math.pi / 2 + i * 2 * math.pi / 5
            x = center[0] + size * math.cos(angle)
            y = center[1] - size * math.sin(angle)
            points.append((x, y))
            
            angle = math.pi / 2 + (i + 0.5) * 2 * math.pi / 5
            x = center[0] + size * 0.4 * math.cos(angle)
            y = center[1] - size * 0.4 * math.sin(angle)
            points.append((x, y))
        
        pygame.draw.polygon(self.screen, fill_color, points)
        pygame.draw.polygon(self.screen, border_color, points, 2)
    
    def _draw_dashed_line(self, start, end, color, width, dash_length):
        """绘制虚线"""
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        distance = math.sqrt(dx**2 + dy**2)
        
        if distance == 0:
            return
        
        dashes = int(distance / dash_length)
        for i in range(0, dashes, 2):
            start_pos = (
                start[0] + (dx * i / dashes),
                start[1] + (dy * i / dashes)
            )
            end_pos = (
                start[0] + (dx * (i + 1) / dashes),
                start[1] + (dy * (i + 1) / dashes)
            )
            pygame.draw.line(self.screen, color, start_pos, end_pos, width)
    
    def close(self):
        """关闭 pygame"""
        pygame.quit()

