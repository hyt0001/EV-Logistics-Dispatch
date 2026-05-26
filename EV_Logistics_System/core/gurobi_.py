import gurobipy as gp
from gurobipy import GRB


def solve_static_gurobi(nodes, tasks, vehicles, config):
    """
    Gurobi静态优化求解器：解决车辆路径+任务分配+充电优化
    参数：
        nodes: 节点列表（如[0,1,2,...,9]）
        tasks: 任务列表（每个task需有id、create_time、pickup_node、delivery_node、weight、deadline）
        vehicles: 车辆列表（如[0,1,2]）
        config: 配置参数
    返回：
        static_plan: 优化后的调度计划（{车辆ID: [(任务ID, 节点, 时间), ...]}）
    """
    # 跳过空任务场景
    if not tasks:
        print("警告：无任务可调度，返回空计划")
        return {v: [] for v in vehicles}

    try:
        # 1. 创建Gurobi模型
        model = gp.Model("EV_Logistics_Optimization")
        model.setParam('OutputFlag', 0)  # 关闭Gurobi日志输出（可选）

        # 2. 定义核心变量（先定义所有可能用到的变量，避免KeyError）
        # 2.1 任务分配变量：x[v, k, t_id] = 1 表示车辆v在第k步执行任务t_id
        x = {}
        # 2.2 时间变量：t[v, t_id] = 车辆v完成任务t_id的时间
        t = {}
        # 2.3 路径变量：y[v, n1, n2] = 1 表示车辆v从节点n1到n2
        y = {}

        # 遍历所有车辆、任务、节点，预定义变量
        task_ids = [task.id for task in tasks]  # 提取所有任务ID
        for v in vehicles:
            # 定义时间变量：覆盖所有任务ID
            for t_id in task_ids:
                t[v, t_id] = model.addVar(
                    lb=0, ub=GRB.INFINITY,
                    vtype=GRB.CONTINUOUS,
                    name=f"time_v{v}_t{t_id}"
                )

            # 定义路径变量：覆盖所有节点对
            for n1 in nodes:
                for n2 in nodes:
                    y[v, n1, n2] = model.addVar(
                        vtype=GRB.BINARY,
                        name=f"path_v{v}_n{n1}_n{n2}"
                    )

            # 定义任务分配变量：覆盖所有任务
            for t_id in task_ids:
                x[v, t_id] = model.addVar(
                    vtype=GRB.BINARY,
                    name=f"assign_v{v}_t{t_id}"
                )

        # 3. 添加约束（确保约束引用的变量都已定义）
        # 3.1 任务只能被一个车辆分配
        for t_id in task_ids:
            model.addConstr(
                gp.quicksum(x[v, t_id] for v in vehicles) <= 1,
                name=f"task_unique_{t_id}"
            )

        # 3.2 任务时间约束：完成时间 ≥ 创建时间，≤ 截止时间
        for task in tasks:
            t_id = task.id
            for v in vehicles:
                # 只有分配了任务的车辆才需要满足时间约束
                model.addConstr(
                    t[v, t_id] >= task.create_time * x[v, t_id],
                    name=f"task_create_time_v{v}_t{t_id}"
                )
                if hasattr(task, 'deadline') and task.deadline:
                    model.addConstr(
                        t[v, t_id] <= task.deadline * x[v, t_id],
                        name=f"task_deadline_v{v}_t{t_id}"
                    )

        # 3.3 车辆载重约束（简化版，根据实际需求调整）
        for v in vehicles:
            total_weight = gp.quicksum(
                task.weight * x[v, t_id]
                for t_id, task in zip(task_ids, tasks)
            )
            model.addConstr(
                total_weight <= config.MAX_LOAD,
                name=f"vehicle_load_v{v}"
            )

        # 3.4 路径连续性约束（简化版）
        for v in vehicles:
            # 每个节点的出度 = 入度（除了起点/终点）
            for n in nodes:
                out_flow = gp.quicksum(y[v, n, n2] for n2 in nodes)
                in_flow = gp.quicksum(y[v, n1, n] for n1 in nodes)
                model.addConstr(out_flow == in_flow, name=f"flow_balance_v{v}_n{n}")

        # 4. 定义目标函数：最小化总行驶时间 + 最小化任务延迟
        obj_terms = []
        # 4.1 最小化总任务完成时间
        obj_terms.append(gp.quicksum(t[v, t_id] for v in vehicles for t_id in task_ids))
        # 4.2 最小化空驶（路径变量的惩罚）
        empty_penalty = 1.0  # 空驶惩罚系数
        obj_terms.append(empty_penalty * gp.quicksum(y[v, n1, n2] for v in vehicles for n1 in nodes for n2 in nodes))

        model.setObjective(gp.quicksum(obj_terms), GRB.MINIMIZE)

        # 5. 求解模型
        model.optimize()

        # 6. 解析结果生成调度计划
        static_plan = {v: [] for v in vehicles}
        if model.status == GRB.OPTIMAL:
            for v in vehicles:
                for t_id in task_ids:
                    if x[v, t_id].X > 0.5:  # 该车辆分配了此任务
                        complete_time = t[v, t_id].X
                        task = [t for t in tasks if t.id == t_id][0]
                        static_plan[v].append({
                            "task_id": t_id,
                            "pickup_node": task.pickup_node,
                            "delivery_node": task.delivery_node,
                            "complete_time": complete_time
                        })
        else:
            print("警告：Gurobi求解未找到最优解，返回空计划")

        return static_plan

    except gp.GurobiError as e:
        print(f"Gurobi求解错误: {e}")
        return {v: [] for v in vehicles}
    except Exception as e:
        print(f"静态优化求解异常: {e}")
        return {v: [] for v in vehicles}