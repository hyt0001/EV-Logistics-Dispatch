from abc import ABC, abstractmethod
import random

class BaseScheduler(ABC):
    def __init__(self, graph):
        self.graph = graph

    @abstractmethod
    def assign_tasks(self, vehicles, pending_tasks, current_time):
        """
        分配任务给车辆
        :param vehicles: 车辆列表
        :param pending_tasks: 待处理任务列表
        :param current_time: 当前时间
        :return: assignment_dict {vehicle_id: task_id}
        """
        pass

class RandomScheduler(BaseScheduler):
    def assign_tasks(self, vehicles, pending_tasks, current_time):
        assignments = {}
        # 简单过滤出空闲车辆
        available_vehicles = [v for v in vehicles if v.status == "IDLE"]
        
        # 这里的逻辑非常简单：随机分配
        random.shuffle(available_vehicles)
        
        for vehicle in available_vehicles:
            if not pending_tasks:
                break
            
            # 简单取第一个任务
            task = pending_tasks[0]
            
            # 简单的可行性检查（仅检查电量是否足够去取货点，不严谨，后续需要完善）
            # 这里先略过严格检查，假设都能去
            assignments[vehicle.id] = task
            pending_tasks.pop(0) # 移除已分配任务
            
        return assignments



