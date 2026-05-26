from .scheduler import BaseScheduler
import random

class NearestNeighborScheduler(BaseScheduler):
    """
    最近任务优先策略 (Baseline)
    核心逻辑：每辆空闲车辆选择离自己最近的可行任务
    """
    def assign_tasks(self, vehicles, pending_tasks, current_time):
        assignments = {}
        
        if not self.graph:
            return {}

        # 筛选空闲车辆
        available_vehicles = [v for v in vehicles if v.status == "IDLE"]
        tasks_to_assign = list(pending_tasks)
        
        if not available_vehicles or not tasks_to_assign:
            return {}
        
        # 获取所有充电站位置
        station_nodes = [n for n, d in self.graph.nodes.items() if d.get('type') == 'station']
        
        # 对每辆空闲车辆进行决策
        for vehicle in available_vehicles:
            if not tasks_to_assign:
                break
                
            best_task = None
            min_pickup_dist = float('inf')
            
            # 遍历所有待分配任务
            for task in tasks_to_assign:
                # 1. 计算去取货点的距离
                dist_to_pickup = self.graph.get_distance(vehicle.loc, task.location)
                if dist_to_pickup == float('inf'):
                    continue  # 不可达，跳过
                
                # 2. 计算取货后去送货点的距离
                dist_to_delivery = self.graph.get_distance(task.location, task.delivery_node_id)
                if dist_to_delivery == float('inf'):
                    continue
                
                # 3. 计算送货后去最近充电站的距离（安全余量）
                min_dist_to_station = 20.0  # 默认保守估计
                if station_nodes:
                    station_dists = []
                    for s_node in station_nodes:
                        d = self.graph.get_distance(task.delivery_node_id, s_node)
                        if d != float('inf'):
                            station_dists.append(d)
                    if station_dists:
                        min_dist_to_station = min(station_dists)
                
                # 4. 电量可行性检查
                total_distance = dist_to_pickup + dist_to_delivery + min_dist_to_station
                energy_required = total_distance * vehicle.energy_consumption
                
                # 宽松的电量检查：只要电量够跑全程的80%就敢接
                if vehicle.battery >= energy_required * 0.8:
                    # 5. 选择最近的任务
                    if dist_to_pickup < min_pickup_dist:
                        min_pickup_dist = dist_to_pickup
                        best_task = task
            
            # 6. 分配任务
            if best_task:
                assignments[vehicle.id] = best_task
                tasks_to_assign.remove(best_task)
                
        return assignments

class CostBenefitScheduler(BaseScheduler):
    """
    性价比优先策略
    核心逻辑：每辆空闲车辆选择性价比最高的可
    Ratio = Task_Value / (Distance_to_Pickup + 0.5 * Distance_Delivery + 1.0)
    - Deadline : * 1.5
    - ???????: * 0.1
    """
    def assign_tasks(self, vehicles, pending_tasks, current_time):
        assignments = {}
        if not self.graph:
            return {}

        available_vehicles = [v for v in vehicles if v.status == "IDLE"]
        if not available_vehicles or not pending_tasks:
            return {}

        tasks_to_assign = list(pending_tasks)

        candidates = []
        for vehicle in available_vehicles:
            for task in tasks_to_assign:
                dist_pickup = self.graph.get_distance(vehicle.loc, task.location)
                if dist_pickup == float('inf'):
                    continue

                dist_delivery = self.graph.get_distance(task.location, task.delivery_node_id)

                # ???????????????????
                total_dist = dist_pickup + dist_delivery + 30.0
                if vehicle.battery < total_dist * vehicle.energy_consumption * 0.8:
                    continue

                # ?????
                ratio = task.value / (dist_pickup + 0.5 * dist_delivery + 1.0)

                # Deadline ????
                if task.deadline is not None:
                    time_left = task.deadline - current_time
                    travel_time = (dist_pickup + dist_delivery) / max(vehicle.speed, 1e-6)
                    if time_left <= travel_time:
                        ratio *= 0.1
                    elif time_left <= travel_time * 1.5:
                        ratio *= 1.5

                candidates.append({
                    'vehicle': vehicle,
                    'task': task,
                    'score': ratio
                })

        candidates.sort(key=lambda x: x['score'], reverse=True)

        assigned_v_ids = set()
        assigned_t_ids = set()

        for cand in candidates:
            v = cand['vehicle']
            t = cand['task']

            if v.id not in assigned_v_ids and t.id not in assigned_t_ids:
                assignments[v.id] = t
                assigned_v_ids.add(v.id)
                assigned_t_ids.add(t.id)

        return assignments

class RLScheduler(BaseScheduler):
    """
    Reinforcement Learning Scheduler (Online, Linear Value Function)
    - Centralized assignment with epsilon-greedy exploration
    - Supports cooperative transfer (relay) via charging stations
    """
    def __init__(self, graph, alpha=0.05, epsilon=0.1, coop_enabled=True):
        super().__init__(graph)
        self.alpha = alpha
        self.epsilon = epsilon
        self.coop_enabled = coop_enabled
        # Feature weights for linear Q approximation
        self.weights = [0.0, 0.8, 0.2, -0.3, -0.1, -0.1, 0.2]
        # Cache: task_id -> feature vector used when assigned
        self.assignment_cache = {}

    def _q_value(self, features):
        return sum(w * f for w, f in zip(self.weights, features))

    def _compute_features(self, vehicle, task, dist_pickup, dist_delivery_leg, current_time, full_delivery_dist=None):
        if full_delivery_dist is None:
            full_delivery_dist = dist_delivery_leg

        # Base ratio feature (matches project ratio definition)
        ratio = task.value / (dist_pickup + 0.5 * dist_delivery_leg + 1.0)

        # Deadline urgency factor uses full travel time (entire task)
        urgency_factor = 1.0
        if task.deadline is not None:
            time_left = task.deadline - current_time
            travel_time_full = (dist_pickup + full_delivery_dist) / max(vehicle.speed, 1e-6)
            if time_left <= travel_time_full:
                urgency_factor = 0.1
            elif time_left <= travel_time_full * 1.5:
                urgency_factor = 1.5
        ratio *= urgency_factor

        # Battery margin (positive means safe)
        energy_required = (dist_pickup + dist_delivery_leg + 30.0) * vehicle.energy_consumption
        battery_margin = (vehicle.battery - energy_required) / max(energy_required, 1.0)

        # Load ratio (closer to 1 is heavier)
        load_ratio = task.weight / max(vehicle.capacity, 1e-6)

        dist_sum = dist_pickup + dist_delivery_leg + 1.0
        pickup_norm = dist_pickup / dist_sum
        delivery_norm = dist_delivery_leg / dist_sum

        # Slack ratio (positive means enough time)
        slack = 0.0
        if task.deadline is not None:
            time_left = task.deadline - current_time
            travel_time_full = (dist_pickup + full_delivery_dist) / max(vehicle.speed, 1e-6)
            slack = (time_left - travel_time_full) / max(travel_time_full, 1.0)
            if slack < -1.0:
                slack = -1.0
            elif slack > 1.0:
                slack = 1.0

        return [1.0, ratio, battery_margin, load_ratio, pickup_norm, delivery_norm, slack]

    def assign_tasks(self, vehicles, pending_tasks, current_time):
        assignments = {}
        if not self.graph:
            return {}

        available_vehicles = [v for v in vehicles if v.status == "IDLE"]
        if not available_vehicles or not pending_tasks:
            return {}

        tasks_to_assign = list(pending_tasks)
        station_nodes = [n for n, d in self.graph.nodes.items() if d.get('type') == 'station']

        candidates = []
        for vehicle in available_vehicles:
            for task in tasks_to_assign:
                # Skip split leg tasks from being split again
                if task.final_delivery_node_id is not None:
                    transfer_allowed = False
                else:
                    transfer_allowed = True

                dist_pickup = self.graph.get_distance(vehicle.loc, task.location)
                if dist_pickup == float('inf'):
                    continue

                dist_delivery = self.graph.get_distance(task.location, task.delivery_node_id)
                if dist_delivery == float('inf'):
                    continue

                # Feasibility check (conservative)
                total_dist = dist_pickup + dist_delivery + 30.0
                if vehicle.battery < total_dist * vehicle.energy_consumption * 0.8:
                    continue

                # Direct assignment candidate
                features = self._compute_features(vehicle, task, dist_pickup, dist_delivery, current_time)
                q_val = self._q_value(features)
                candidates.append({
                    'vehicle': vehicle,
                    'task': task,
                    'score': q_val,
                    'transfer_to': None,
                    'features': features
                })

                # Cooperative transfer candidate (relay via station)
                if self.coop_enabled and transfer_allowed and station_nodes:
                    best_transfer = None
                    best_transfer_score = None
                    best_features = None

                    for s_node in station_nodes:
                        dist_to_transfer = self.graph.get_distance(task.location, s_node)
                        if dist_to_transfer == float('inf'):
                            continue
                        features_t = self._compute_features(
                            vehicle, task, dist_pickup, dist_to_transfer, current_time, full_delivery_dist=dist_delivery
                        )
                        q_t = self._q_value(features_t)
                        if best_transfer is None or q_t > best_transfer_score:
                            best_transfer = s_node
                            best_transfer_score = q_t
                            best_features = features_t

                    if best_transfer is not None:
                        candidates.append({
                            'vehicle': vehicle,
                            'task': task,
                            'score': best_transfer_score,
                            'transfer_to': best_transfer,
                            'features': best_features
                        })

        if not candidates:
            return {}

        # Epsilon-greedy: randomize ranking with probability epsilon
        if random.random() < self.epsilon:
            random.shuffle(candidates)
        else:
            candidates.sort(key=lambda x: x['score'], reverse=True)

        assigned_v_ids = set()
        assigned_t_ids = set()

        for cand in candidates:
            v = cand['vehicle']
            t = cand['task']
            transfer_node = cand.get('transfer_to')

            if v.id in assigned_v_ids or t.id in assigned_t_ids:
                continue

            # Apply transfer (relay) decision
            if transfer_node is not None and t.final_delivery_node_id is None:
                t.final_delivery_node_id = t.delivery_node_id
                t.delivery_node_id = transfer_node
                if t.original_task_id is None:
                    t.original_task_id = t.id

            assignments[v.id] = t
            assigned_v_ids.add(v.id)
            assigned_t_ids.add(t.id)

            # Cache features for learning update
            self.assignment_cache[t.id] = cand.get('features')

        return assignments

    # --- RL update hooks ---
    def on_task_complete(self, task, reward, current_time):
        features = self.assignment_cache.pop(task.id, None)
        if features is None:
            return
        pred = self._q_value(features)
        error = reward - pred
        for i in range(len(self.weights)):
            self.weights[i] += self.alpha * error * features[i]

    def on_task_expired(self, task, reward, current_time):
        features = self.assignment_cache.pop(task.id, None)
        if features is None:
            return
        pred = self._q_value(features)
        error = reward - pred
        for i in range(len(self.weights)):
            self.weights[i] += self.alpha * error * features[i]

    def on_task_transfer(self, task, current_time):
        # Provide a small shaping reward for successful handoff
        features = self.assignment_cache.pop(task.id, None)
        if features is None:
            return
        reward = max(1.0, task.value * 0.2)
        pred = self._q_value(features)
        error = reward - pred
        for i in range(len(self.weights)):
            self.weights[i] += self.alpha * error * features[i]

