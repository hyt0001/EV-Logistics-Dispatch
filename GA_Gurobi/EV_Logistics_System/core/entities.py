import math

class Task:
    def __init__(self, task_id, create_time, location, delivery_node_id, weight, deadline=None, value=10):
        self.id = task_id
        self.create_time = create_time
        self.location = location
        self.pickup_node_id = location
        self.delivery_node_id = delivery_node_id
        self.weight = weight
        self.status = "PENDING"
        self.deadline = deadline
        self.value = value
        self.assigned_vehicle_id = None

        self.pickup_time = None
        self.complete_time = None
        
        # 多车协同/中转相关字段
        self.final_delivery_node_id = None  # 如果此字段不为空，说明 delivery_node_id 只是中转点
        self.original_task_id = None        # 如果是第二段任务，记录源任务ID

    def __repr__(self):
        info = f"Task({self.id}, Loc:{self.location}->{self.delivery_node_id}"
        if self.final_delivery_node_id:
             info += f"->{self.final_delivery_node_id}(Final)"
        info += f", W:{self.weight:.1f}, DL:{self.deadline}, St:{self.status})"
        return info

class ChargingStation:
    def __init__(self, station_id, loc, capacity=2, charging_speed=5.0):
        self.id = station_id
        self.loc = loc
        self.capacity = capacity
        self.charging_speed = charging_speed
        self.queue = []
        self.charging_vehicles = []

    def has_spot(self):
        return len(self.charging_vehicles) < self.capacity

    def join_queue(self, vehicle):
        if vehicle not in self.queue and vehicle not in self.charging_vehicles:
            self.queue.append(vehicle)
            vehicle.status = "WAITING"

    def process_queue(self):
        while self.queue and self.has_spot():
            vehicle = self.queue.pop(0)
            self.start_charging(vehicle)

    def start_charging(self, vehicle):
        self.charging_vehicles.append(vehicle)
        vehicle.status = "CHARGING"

    def step(self):
        for v in self.charging_vehicles[:]:
            charge_amount = self.charging_speed
            v.charge(charge_amount)
            if v.battery >= v.max_battery:
                self.charging_vehicles.remove(v)
                v.status = "IDLE"
        
        self.process_queue()

    def __repr__(self):
        return f"Station({self.id}, Loc:{self.loc}, Q:{len(self.queue)}, Charging:{len(self.charging_vehicles)})"

class Vehicle:
    def __init__(self, vehicle_id, loc, max_battery, max_load, speed, energy_consumption):
        self.id = vehicle_id
        self.loc = loc
        self.max_battery = max_battery
        self.battery = max_battery
        self.capacity = max_load
        self.current_load = 0.0
        self.speed = speed
        self.energy_consumption = energy_consumption
        self.max_load = 10
        self.status = "IDLE"
        self.just_picked = False
        self.current_task = None
        self.route = []
        self.route_index = -1

        self.path = []
        self.target_node = None
        self.distance_to_target = 0.0
        self.visual_path = []  # remaining planned nodes for drawing
        self.total_distance_traveled = 0.0

        # 标记：是否刚刚到达目的地（需要在下一帧处理）
        self.just_arrived = False

    def assign_task(self, task, path_to_pickup):
        self.current_task = task
        self.status = "MOVING_TO_PICKUP"
        self.set_path(path_to_pickup)
        task.status = "IN_PROGRESS"
        task.assigned_vehicle_id = self.id

    def set_path(self, path):
        """设定行驶路径"""
        self.path = list(path) if path else []
        self.visual_path = list(path) if path else []
        
        # 移除起点（如果路径的第一个点是当前位置）
        if self.path and self.path[0] == self.loc:
            self.path.pop(0)
        if self.visual_path and self.visual_path[0] == self.loc:
            self.visual_path.pop(0)
        
        # 开始第一段行程
        if self.path:
            self.next_hop()
        else:
            # 路径为空：已经在目的地了！
            # 设置标记，让simulation在下一帧立即处理到达逻辑
            self.target_node = None
            self.distance_to_target = 0.0
            self.just_arrived = True

    def next_hop(self):
        """准备前往下一个节点"""
        if not self.path:
            self.target_node = None
            self.distance_to_target = None
            self.just_arrived = True
            return

        self.target_node = self.path.pop(0)
        # 修复：从 -1.0 改为 0.0，后续由 simulation 计算真实距离
        self.distance_to_target = None
        # 更新剩余可视化路径（包含当前目标和之后节点）
        self.visual_path = [self.target_node] + list(self.path)

    def arrive_at_destination(self):

        # 如果还有路径
        if self.path:

            # 去下一个节点
            self.target_node = self.path.pop(0)

            self.distance_to_target = None

        else:

            # 完成路径
            self.target_node = None
            self.distance_to_target = None

    def charge(self, amount):
        self.battery += amount
        if self.battery > self.max_battery:
            self.battery = self.max_battery

    def consume_energy(self, distance):
        cost = distance * self.energy_consumption
        self.battery -= cost
        if self.battery < 0:
            self.battery = 0

    def __repr__(self):
        state_info = self.status
        if self.target_node is not None:
            state_info += f"->{self.target_node}"
        return f"Vehicle({self.id}, St:{state_info}, Bat:{self.battery:.1f})"

