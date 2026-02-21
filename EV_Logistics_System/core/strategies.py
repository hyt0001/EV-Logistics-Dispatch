from .scheduler import BaseScheduler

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
    效益优先策略：
    Score = Task_Value / (Distance_to_Pickup + Distance_Delivery + 1.0)
    优先分配单位距离收益最高的任务。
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
                if dist_pickup == float('inf'): continue
                
                dist_delivery = self.graph.get_distance(task.location, task.delivery_node_id)
                
                # 电量检查
                total_dist = dist_pickup + dist_delivery + 30.0
                if vehicle.battery < total_dist * vehicle.energy_consumption * 0.8:
                    continue
                    
                # 计算效益分
                # 调整1：降低距离的惩罚权重
                cost = dist_pickup * 0.2 + dist_delivery * 0.1
                
                # 调整2：引入任务等待时间权重，防止老任务饿死
                wait_time = current_time - task.create_time
                wait_bonus = 1.0 + (wait_time / 100.0) # 每等待100步，权重+100%
                
                ratio = (task.value * wait_bonus) / (cost + 1.0)
                
                # [新增] 尝试多车协同/中转策略 (Transfer Strategy)
                # 条件：任务总距离较远，且尚未被切分过
                if (dist_delivery > 50 or dist_pickup > 50) and not task.final_delivery_node_id:
                     # 寻找一个合适的中转点（例如最近的充电站，或者任意顺路的站）
                     # 这里简化：遍历所有充电站，看是否有作为中转点能极大提升第一段性价比的
                     station_nodes = [n for n, d in self.graph.nodes.items() if d.get('type') == 'station']
                     
                     best_transfer_node = None
                     best_transfer_score = -1
                     
                     for s_node in station_nodes:
                         dist_to_transfer = self.graph.get_distance(task.location, s_node)
                         dist_pickup_transfer = self.graph.get_distance(vehicle.loc, task.location)
                         
                         if dist_to_transfer == float('inf') or dist_pickup_transfer == float('inf'):
                             continue
                             
                         # 中转方案的第一段成本
                         transfer_cost = dist_pickup_transfer * 0.2 + dist_to_transfer * 0.1
                         # 假设转运能带来额外价值（如节省车辆去远处的时间）
                         # 这里给予一个"分段奖励"，鼓励长途任务切分
                         transfer_ratio = (task.value * wait_bonus * 1.2) / (transfer_cost + 1.0)
                         
                         if transfer_ratio > ratio and transfer_ratio > best_transfer_score:
                             best_transfer_score = transfer_ratio
                             best_transfer_node = s_node
                     
                     # 如果找到更优的中转方案，替换当前的直达评分
                     if best_transfer_node:
                         # 标记这是一个建议的中转方案，稍后在分配时执行拆分
                         ratio = best_transfer_score
                         # 我们不能直接在这里改 task，因为 task 可能还要被其他车辆评估
                         # 也不方便在这里存状态。
                         # 简单的做法：如果这个 candidate 最终中标，我们再在分配循环里做拆分。
                         # 但为了简便，我们这里只修改 ratio，让它更有机会排到前面。
                         # 并在 candidate 字典里记录 'transfer_node': best_transfer_node
                         pass
                else:
                    best_transfer_node = None

                if task.deadline:
                    time_left = task.deadline - current_time
                    if time_left < (dist_pickup + dist_delivery) / vehicle.speed:
                        ratio *= 0.1 
                    elif time_left < 200:
                        # 调整3：提高临期任务的紧急程度权重
                        ratio *= 5.0  # 再次大幅提高临期权重，确保不超时
                
                candidates.append({
                    'vehicle': vehicle,
                    'task': task,
                    'score': ratio,
                    'transfer_to': best_transfer_node # 记录建议的中转点
                })
        
        candidates.sort(key=lambda x: x['score'], reverse=True)
        
        assigned_v_ids = set()
        assigned_t_ids = set()
        
        for cand in candidates:
            v = cand['vehicle']
            t = cand['task']
            transfer_node = cand.get('transfer_to')
            
            if v.id not in assigned_v_ids and t.id not in assigned_t_ids:
                # 如果这个分配方案是基于中转的，立即执行任务拆分
                if transfer_node:
                    # 修改原任务为：Origin -> TransferNode
                    # 并标记 final_delivery_node_id 为原目的地
                    # 注意：这会永久修改 pending_tasks 里的这个任务对象
                    t.final_delivery_node_id = t.delivery_node_id
                    t.delivery_node_id = transfer_node
                    # print(f"Strategy: Splitting Task {t.id} -> Transfer at {transfer_node}")
                
                assignments[v.id] = t
                assigned_v_ids.add(v.id)
                assigned_t_ids.add(t.id)
                
        return assignments
