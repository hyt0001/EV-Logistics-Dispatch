import random
import copy

class GeneticOptimizer:
    def __init__(self, graph, pop_size=50, generations=100):
        self.graph = graph
        self.pop_size = pop_size
        self.generations = generations
        
    def solve(self, vehicles, tasks):
        """
        求解静态 VRP 问题
        :param vehicles: 车辆列表 (Snapshot)
        :param tasks: 任务列表 (Snapshot)
        :return: best_solution (raw chromosome), best_score
        """
        if not tasks:
            return [], 0
            
        # 1. 初始化种群
        population = self._init_population(vehicles, tasks)
        best_fitness = -float('inf')
        best_individual = None
        
        # 2. 进化循环
        for gen in range(self.generations):
            # 评估
            fitness_scores = [self._calculate_fitness(ind, vehicles, tasks) for ind in population]
            
            # 记录最优
            for i, score in enumerate(fitness_scores):
                if score > best_fitness:
                    best_fitness = score
                    best_individual = copy.deepcopy(population[i])
            
            # 选择 (锦标赛)
            next_gen = []
            while len(next_gen) < self.pop_size:
                parent1 = self._tournament_select(population, fitness_scores)
                parent2 = self._tournament_select(population, fitness_scores)
                
                # 交叉
                child = self._crossover(parent1, parent2)
                
                # 变异
                self._mutate(child, len(vehicles))
                
                next_gen.append(child)
                
            population = next_gen
            
        return best_individual, best_fitness
        
    def _init_population(self, vehicles, tasks):
        # 染色体结构: 一个列表，长度等于任务数。
        # chromosome[i] = vehicle_index (表示第i个任务分配给谁)
        population = []
        num_vehicles = len(vehicles)
        
        for _ in range(self.pop_size):
            # 随机分配
            chromosome = [random.randint(0, num_vehicles-1) for _ in tasks]
            population.append(chromosome)
        return population
        
    def _calculate_fitness(self, chromosome, vehicles, tasks):
        # 将染色体解码为 {vehicle_index: [task_obj...]}
        v_tasks = {i: [] for i in range(len(vehicles))}
        for i, v_idx in enumerate(chromosome):
            v_tasks[v_idx].append(tasks[i])
            
        total_score = 0
        
        # 对每辆车，计算其路径成本和收益
        for i, vehicle in enumerate(vehicles):
            my_tasks = v_tasks[i]
            if not my_tasks: continue
            
            # 简单的贪心排序：这辆车内部按距离排序任务 (TSP简化)
            current_loc = vehicle.loc
            current_time = 0 # 相对时间
            
            unvisited = list(my_tasks)
            while unvisited:
                # 找最近的
                # 注意：这里需要 try-except 防止图不可达
                try:
                    unvisited.sort(key=lambda t: self.graph.get_distance(current_loc, t.location))
                except:
                    pass
                    
                task = unvisited.pop(0)
                
                # 模拟执行
                dist_pickup = self.graph.get_distance(current_loc, task.location)
                dist_delivery = self.graph.get_distance(task.location, task.delivery_node_id)
                
                if dist_pickup == float('inf') or dist_delivery == float('inf'):
                    # 惩罚不可达
                    total_score -= 100
                    continue

                # 简单耗时累加 (忽略充电，假设电量无限，只算理论收益上限)
                arrival_time = current_time + (dist_pickup + dist_delivery) / vehicle.speed
                
                score = task.value
                # 扣除超时
                if task.deadline: # 这里的 deadline 是绝对时间，需要转换或者在外部传入相对差
                    # 简化：假设 deadline 是很大的绝对值，这里只算 越快越好
                    pass
                
                # 减去路程成本
                score -= (dist_pickup + dist_delivery) * 0.1
                
                total_score += score
                current_loc = task.delivery_node_id
                
        return total_score

    def _tournament_select(self, population, scores, k=3):
        candidates_indices = random.sample(range(len(population)), k)
        best_idx = max(candidates_indices, key=lambda i: scores[i])
        return list(population[best_idx]) # Copy
        
    def _crossover(self, p1, p2):
        # 单点交叉
        if len(p1) < 2: return p1
        point = random.randint(1, len(p1)-1)
        child = p1[:point] + p2[point:]
        return child
        
    def _mutate(self, chromosome, num_vehicles):
        # 随机改变一个基因（把某个任务换给别的车）
        if random.random() < 0.1 and len(chromosome) > 0:
            idx = random.randint(0, len(chromosome)-1)
            chromosome[idx] = random.randint(0, num_vehicles-1) 

