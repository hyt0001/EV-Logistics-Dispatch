import os
import random
from datetime import datetime
from .entities import Task
from .map_graph import Graph
from .scheduler import BaseScheduler
from .. import config

class Simulation:
    def __init__(self, scheduler: BaseScheduler):
        self.time = 0
        self.graph = Graph()
        self.vehicles = []
        self.stations = []
        self.pending_tasks = []
        self.active_tasks = []
        self.completed_tasks = []
        self.scheduler = scheduler
        self.scheduler.graph = self.graph
        
        self.total_score = 0
        self.total_delay = 0
        
        self.run_log_path = self._prepare_run_log()
        self._initialize_world()
        self._log_map_snapshot()

    def _initialize_world(self):
        self.graph.generate_random_map(config.NUM_NODES, config.MAP_WIDTH, config.MAP_HEIGHT, config.CONNECTION_RADIUS)
        
        station_nodes = random.sample(list(self.graph.nodes.keys()), config.NUM_STATIONS)
        from .entities import ChargingStation
        self.stations = []
        for i, node_id in enumerate(station_nodes):
            self.graph.nodes[node_id]['type'] = 'station'
            station = ChargingStation(i, node_id, capacity=2, charging_speed=config.CHARGING_SPEED)
            self.stations.append(station)
            
        from .entities import Vehicle
        start_nodes = random.choices(list(self.graph.nodes.keys()), k=config.NUM_VEHICLES)
        for i in range(config.NUM_VEHICLES):
            v = Vehicle(i, start_nodes[i], config.BATTERY_CAPACITY, config.MAX_LOAD, config.SPEED, config.ENERGY_CONSUMPTION)
            self.vehicles.append(v)
        
        print(f"[INIT] Map: {len(self.graph.nodes)} nodes, {len(list(self.graph.G.edges()))} edges")
        print(f"[INIT] Vehicles: {len(self.vehicles)}, Stations: {len(self.stations)}")
            
    def step(self):
        self.time += 1
        
        # 1. 生成新任务
        old_pending_count = len(self.pending_tasks)
        self._generate_new_tasks()
        if len(self.pending_tasks) > old_pending_count:
            new_task = self.pending_tasks[-1]
            print(f"[T={self.time}] New Task {new_task.id}: {new_task.location} -> {new_task.delivery_node_id}")
        
        # 2. 车辆物理移动
        self._update_vehicles_movement()
        
        # 3. 充电站逻辑
        for station in self.stations:
            station.step()
            
        # 4. 调度
        idle_vehicles = [v for v in self.vehicles if v.status == "IDLE"]
        if self.pending_tasks and idle_vehicles:
            assignments = self.scheduler.assign_tasks(self.vehicles, self.pending_tasks, self.time)
            if assignments:
                print(f"[T={self.time}] Assignments: {list(assignments.keys())} -> Tasks {[assignments[vid].id for vid in assignments]}")
            self._apply_assignments(assignments)

        # 5. 低电量回充
        idle_vehicles = [v for v in self.vehicles if v.status == "IDLE"]
        for v in idle_vehicles:
            if v.battery < v.max_battery * 0.3:
                min_dist = float('inf')
                target_station = None
                for s in self.stations:
                    dist = self.graph.get_distance(v.loc, s.loc)
                    if dist < min_dist:
                        min_dist = dist
                        target_station = s
                
                if target_station:
                    if v.loc != target_station.loc:
                        v.status = "MOVING_TO_STATION"
                        path, _ = self.graph.get_shortest_path(v.loc, target_station.loc)
                        v.set_path(path)
                    else:
                        target_station.join_queue(v)
        
        # 6. 检查过期
        self._check_expired_tasks()
        
        # 7. 状态汇报
        if self.time % 100 == 0:
            print(f"\n=== Time {self.time} ===")
            print(f"Score: {self.total_score:.1f}, Pending: {len(self.pending_tasks)}, Active: {len(self.active_tasks)}, Completed: {len(self.completed_tasks)}")
            for v in self.vehicles:
                print(f"  {v}")
        
    def _update_vehicles_movement(self):
        for v in self.vehicles:
            if v.status in ["CHARGING", "WAITING", "IDLE"]:
                continue
            
            # 检查是否刚刚到达（路径为空的特殊情况）
            if hasattr(v, 'just_arrived') and v.just_arrived:
                v.just_arrived = False
                self._handle_arrival(v)
                continue
                
            if v.target_node is not None and v.distance_to_target < 0:
                dist = self.graph.get_distance(v.loc, v.target_node)
                v.distance_to_target = dist
            
            if v.target_node is not None:
                move_dist = min(v.speed, v.distance_to_target)
                v.distance_to_target -= move_dist
                v.total_distance_traveled += move_dist
                v.consume_energy(move_dist)
                
                if v.distance_to_target <= 0:
                    v.loc = v.target_node
                    v.arrive_at_destination()
                    
                    self._handle_arrival(v)
                    
                    if v.path and v.status not in ["IDLE", "WAITING", "CHARGING"]:
                        # 只有当 handle_arrival 没有设置新目标时，才取下一个跳点
                        if v.target_node is None:
                            v.next_hop()
                            
                        if v.target_node is not None:
                             dist = self.graph.get_distance(v.loc, v.target_node)
                             v.distance_to_target = dist

    def _handle_arrival(self, vehicle):
        if vehicle.status == "MOVING_TO_PICKUP":
            if vehicle.current_task and vehicle.loc == vehicle.current_task.location:
                vehicle.current_task.pickup_time = self.time
                print(f"[T={self.time}] V{vehicle.id} picked up Task {vehicle.current_task.id}")
                path, dist = self.graph.get_shortest_path(vehicle.loc, vehicle.current_task.delivery_node_id)
                # Debug: show planned delivery path for inspection
                print(f"[T={self.time}] V{vehicle.id} delivery path: {path} (dist: {dist:.1f})")
                vehicle.status = "MOVING_TO_DELIVERY"
                vehicle.set_path(path)
                
        elif vehicle.status == "MOVING_TO_DELIVERY":
             if vehicle.current_task and vehicle.loc == vehicle.current_task.delivery_node_id:
                task = vehicle.current_task
                
                # 检查是否为协同任务的第一段（到达中转点）
                if task.final_delivery_node_id is not None:
                     print(f"[T={self.time}] V{vehicle.id} arrived at Transfer Node {vehicle.loc} for Task {task.id}")
                     
                     # 生成第二段任务 (Transfer -> Final)
                     # 继承原任务属性，ID设为 "X-Leg2"
                     new_task_id = f"{task.original_task_id if task.original_task_id else task.id}-Leg2"
                     # 寻找第二段的截止时间：原 deadline
                     
                     new_task = Task(new_task_id, task.create_time, 
                                     vehicle.loc, task.final_delivery_node_id, 
                                     task.weight, deadline=task.deadline, value=task.value)
                     new_task.original_task_id = task.original_task_id if task.original_task_id else task.id
                     
                     self.pending_tasks.append(new_task)
                     self._log_task_creation(new_task)
                     print(f"[T={self.time}] Generated Leg-2 Task {new_task.id}: {new_task.location} -> {new_task.delivery_node_id}")
                     
                     # 标记第一段完成（但不计分，或者只记一半分？）
                     # 这里简单起见，暂不给第一段算分，等最终完成再算
                     # 或者给一点辛苦分
                     task.status = "TRANSFERRED"
                     self.active_tasks.remove(task)
                     # 不加入 completed_tasks 避免重复统计完成数？或者加进去作为"子任务完成"
                     self.completed_tasks.append(task) 
                     
                     if hasattr(self.scheduler, 'on_task_transfer'):
                         self.scheduler.on_task_transfer(task, self.time)

                else:
                    # 正常完成
                    task.complete_time = self.time
                    task.status = "COMPLETED"
                    self.active_tasks.remove(task)
                    self.completed_tasks.append(task)
                    
                    score = self._calculate_score(task)
                    if hasattr(self.scheduler, 'on_task_complete'):
                        self.scheduler.on_task_complete(task, score, self.time)
                    print(f"[T={self.time}] V{vehicle.id} delivered Task {task.id}! Score: +{self.total_score:.1f}")
                
                vehicle.current_task = None
                vehicle.status = "IDLE"
                
        elif vehicle.status == "MOVING_TO_STATION":
            station = next((s for s in self.stations if s.loc == vehicle.loc), None)
            if station:
                station.join_queue(vehicle)

    def _calculate_score(self, task):
        score = task.value
        if task.complete_time and task.create_time:
             time_taken = task.complete_time - task.create_time
             score += max(0, 100 - time_taken * 0.1)

        if task.deadline:
            if task.complete_time <= task.deadline:
                score += (task.deadline - task.complete_time) * 0.5
            else:
                score -= (task.complete_time - task.deadline) * 1.0
        
        self.total_score += score
        return score

    def _generate_new_tasks(self):
        if random.random() < config.TASK_GENERATION_PROBABILITY:
            task_id = len(self.completed_tasks) + len(self.active_tasks) + len(self.pending_tasks) + 1
            nodes = list(self.graph.nodes.keys())
            pickup, delivery = random.sample(nodes, 2)
            weight = random.uniform(1, config.MAX_LOAD)
            
            _, dist = self.graph.get_shortest_path(pickup, delivery)
            deadline = self.time + (dist / config.SPEED) * 3 + 100
            
            new_task = Task(task_id, self.time, pickup, delivery, weight, deadline=deadline)
            self.pending_tasks.append(new_task)
            self._log_task_creation(new_task)

    def _apply_assignments(self, assignments):
        for vid, task in assignments.items():
            vehicle = next(v for v in self.vehicles if v.id == vid)
            
            if task in self.pending_tasks:
                self.pending_tasks.remove(task)
                self.active_tasks.append(task)
            
            path, dist = self.graph.get_shortest_path(vehicle.loc, task.location)
            print(f"[T={self.time}] V{vid} starting Task {task.id}, path length: {len(path)}, dist: {dist:.1f}")
            vehicle.assign_task(task, path)
            if hasattr(self.scheduler, 'on_assign'):
                self.scheduler.on_assign(vehicle, task, self.time)

    def _check_expired_tasks(self):
        for task in self.pending_tasks[:]:
            if task.deadline and self.time > task.deadline:
                task.status = "EXPIRED"
                self.pending_tasks.remove(task)
                self.total_score -= 50
                if hasattr(self.scheduler, 'on_task_expired'):
                    self.scheduler.on_task_expired(task, -50, self.time)

    def _prepare_run_log(self):
        """Create a file path for the current simulation run log."""
        logs_dir = os.path.join(os.getcwd(), "run_logs")
        os.makedirs(logs_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        return os.path.join(logs_dir, f"map_run_{timestamp}.txt")

    def _log_map_snapshot(self):
        """Record generated map nodes, edges, stations, and vehicle spawn points."""
        lines = []
        lines.append("=== Map Snapshot ===\n")
        lines.append(f"Generated at: {datetime.now().isoformat()}\n")
        lines.append(f"Map size: {config.MAP_WIDTH} x {config.MAP_HEIGHT}\n")
        lines.append(f"Nodes: {len(self.graph.nodes)}, Edges: {len(list(self.graph.G.edges()))}\n\n")

        lines.append("[Nodes]\n")
        for nid, data in sorted(self.graph.nodes.items(), key=lambda x: x[0]):
            x, y = data['pos']
            ntype = data.get('type', 'intersection')
            lines.append(f"  - Node {nid}: ({x:.2f}, {y:.2f}), type={ntype}\n")
        lines.append("\n[Edges]\n")
        for u, v, attr in sorted(self.graph.G.edges(data=True)):
            lines.append(f"  - {u} <-> {v}, dist={attr.get('weight', 0):.2f}\n")

        lines.append("\n[Stations]\n")
        for s in self.stations:
            lines.append(f"  - Station S{s.id} at node {s.loc}\n")

        lines.append("\n[Vehicle Spawn]\n")
        for v in self.vehicles:
            lines.append(f"  - Vehicle V{v.id} start at node {v.loc}\n")

        lines.append("\n")
        with open(self.run_log_path, "a", encoding="utf-8") as f:
            f.writelines(lines)

    def _log_task_creation(self, task):
        """Append task creation info to the run log."""
        pickup_pos = self.graph.nodes[task.location]['pos']
        delivery_pos = self.graph.nodes[task.delivery_node_id]['pos']
        line = (f"[T={self.time}] Task {task.id}: {task.location}({pickup_pos[0]:.2f},{pickup_pos[1]:.2f})"
                f" -> {task.delivery_node_id}({delivery_pos[0]:.2f},{delivery_pos[1]:.2f}), "
                f"weight={task.weight:.1f}, deadline={task.deadline}\n")
        with open(self.run_log_path, "a", encoding="utf-8") as f:
            f.write(line)
