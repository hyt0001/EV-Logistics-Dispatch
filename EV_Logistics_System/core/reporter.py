"""
新能源物流车队调度系统 - 算法报告生成器
支持策略：nearest / value / ga_oracle / gurobi_oracle（兼容 ga / gurobi）
"""
import json
import time
from datetime import datetime


class AlgorithmReporter:
    def __init__(self, simulation):
        self.sim = simulation
        self.start_time = time.time()
        self.metrics = {
            'total_tasks_generated': 0,
            'tasks_completed': 0,
            'tasks_expired': 0,
            'total_distance_traveled': 0,
            'total_energy_consumed': 0,
            'average_completion_time': 0,
            'vehicle_utilization': [],
            'timeline_events': []
        }

    def _estimate_total_tasks(self):
        # Oracle mode keeps a canonical full-task map.
        if hasattr(self.sim, "oracle_task_by_id") and getattr(self.sim, "oracle_task_by_id"):
            return len(self.sim.oracle_task_by_id)

        # Replay mode can expose a stable loaded task total.
        loaded_total = getattr(self.sim, "loaded_task_total", 0)
        if loaded_total:
            return int(loaded_total)

        # Fallback: unique tasks visible in current lists.
        task_ids = set()
        for task_list in (
            self.sim.completed_tasks,
            self.sim.active_tasks,
            self.sim.pending_tasks,
            getattr(self.sim, "future_tasks", []),
        ):
            for t in task_list:
                task_ids.add(getattr(t, "id", t))
        return len(task_ids)

    def collect_metrics(self):
        self.metrics['tasks_completed'] = len(self.sim.completed_tasks)
        self.metrics['tasks_expired'] = len([t for t in self.sim.pending_tasks if t.status == "EXPIRED"])
        self.metrics['total_tasks_generated'] = self._estimate_total_tasks()
        total_dist = sum(v.total_distance_traveled for v in self.sim.vehicles)
        self.metrics['total_distance_traveled'] = total_dist

        if self.sim.completed_tasks:
            completion_times = [
                t.complete_time - t.create_time
                for t in self.sim.completed_tasks
                if t.complete_time is not None and t.create_time is not None
            ]
            if completion_times:
                self.metrics['average_completion_time'] = sum(completion_times) / len(completion_times)

        for v in self.sim.vehicles:
            self.metrics['vehicle_utilization'].append({
                'vehicle_id': v.id,
                'distance': v.total_distance_traveled,
                'battery_used': v.max_battery - v.battery,
                'final_battery_pct': int((v.battery / v.max_battery) * 100)
            })

    def _algo_description(self, strategy_name):
        if strategy_name == 'nearest':
            return """
【算法名称】最近任务优先调度策略 (Nearest Neighbor Scheduling Strategy)

【算法原理】
贪心启发式：空闲车辆选择距离最近的可行任务，分配前进行电量可行性检查。

【算法优点】
- 响应速度快，计算复杂度低，实现简单
- 空驶距离较短（优先最近任务）

【算法缺点】
- 局部最优，不考虑任务价值与截止时间
- 可能导致车辆分布不均"""

        elif strategy_name == 'value':
            return """
【算法名称】效益优先调度策略 (Cost-Benefit / Value-Based Strategy)

【算法原理】
核心公式：性价比 = 任务价值 / (接单距离×0.2 + 送货距离×0.1 + 1.0)
临期任务权重×5.0（加急），来不及完成的任务权重×0.1（放弃）。

【算法优点】
- 追求单位里程收益最大化，自动过滤劣质任务
- 临期任务有加权保护机制

【算法缺点】
- 需计算所有（车辆-任务）对的评分，复杂度较高
- 偏远低价任务可能被长期搁置"""

        elif strategy_name in ('gurobi', 'gurobi_oracle'):
            algo_name = (
                "Gurobi Oracle（静态全局最优基线）"
                if strategy_name == "gurobi_oracle"
                else "Gurobi 静态全局优化调度策略（非主实验默认）"
            )
            return f"""
【算法名称】{algo_name}

【算法原理】
上帝视角，仿真开始前：
1) 获取全部任务，建立混合整数规划（MIP）模型
2) 目标：最小化总行驶距离；约束：任务唯一分配、载重、续航（允许中途充电×10）
3) Gurobi 精确求解后生成全局路径，仿真严格按计划执行

【算法优点】
- 数学意义上的全局最优解，是其他策略的理论上界
- 路径效率最高，SOC 管理最稳定

【算法缺点】
- 需提前知道所有任务（不适合实时场景）
- 依赖商业 Gurobi 许可证，大规模问题求解时间长"""

        # ================================================================
        # [GA新增] 遗传算法策略算法说明
        # ================================================================
        elif strategy_name in ('ga', 'ga_oracle'):
            ga_name = (
                "GA Oracle（静态全局启发式基线）"
                if strategy_name == "ga_oracle"
                else "遗传算法静态启发式调度策略 (Genetic Algorithm Static Strategy)"
            )
            return """
【算法名称】""" + ga_name + """

【算法原理】
同样采用上帝视角，仿真开始前运行遗传算法：

1) 编码（分配编码）：
   chromosome[i] = v，表示任务 i 分配给车辆 v
   车辆内执行顺序由贪心最近邻在运行时确定（压缩搜索空间）

2) 适应度函数：
   fitness = -(总行驶距离 + 惩罚项)
   惩罚：载重超限×1e4 / 里程超限×1e3 / 不可达路径×1e7

3) 遗传操作：
   - 选择：锦标赛选择（tournament_size=3）
   - 交叉：均匀交叉（每基因以 0.5 概率来自父本1或父本2）
   - 变异：随机替换变异 + 交换变异双重机制
   - 精英策略：每代保留最优 5 个个体，防止退化
   - 早停：连续 40 代无改善则提前终止

4) 结果解码：最优染色体 → 贪心排序 → 节点路径 → vehicle_paths/vehicle_tasks

【算法优点】
- 无需 Gurobi 许可证，纯 Python 实现（random + copy）
- 近似最优，启发式全局搜索质量高
- 超参数可调，灵活适应不同规模问题

【算法缺点】
- 同样需要上帝视角（不适合实时动态场景）
- 不保证全局最优（与 Gurobi 存在一定差距）
- 求解时间随任务量和迭代次数增加而增长

【与 Gurobi 的核心差异】
Gurobi：精确算法，数学保证全局最优，需商业许可证
GA    ：启发式，近似最优，开源免费，求解时间可控
小规模问题（< 50 任务）差距通常 < 15%；适合无 Gurobi 许可证的生产环境"""

        else:
            return f"\n策略 {strategy_name} 的说明暂未定义。\n"

    def _algo_characteristics(self, strategy_name):
        lines = []
        if strategy_name == 'nearest':
            lines = ["  [+] 响应速度: 优秀（贪心策略，O(V×T)复杂度）",
                     "  [+] 空驶距离: 较短（优先最近任务）",
                     "  [~] 全局最优性: 一般（局部贪心）",
                     "  [~] 任务价值考虑: 无（仅考虑距离）"]
        elif strategy_name == 'value':
            lines = ["  [+] 响应速度: 良好",
                     "  [+] 收益最大化: 优秀（优先高性价比任务）",
                     "  [~] 公平性: 较差（偏远低价任务可能饿死）",
                     "  [~] 全局最优性: 一般（贪心策略）"]
        elif strategy_name in ('gurobi', 'gurobi_oracle'):
            lines = ["  [+] 全局最优性: 精确最优（MIP 精确求解）",
                     "  [+] 路径效率: 最优（最小化总行驶距离）",
                     "  [-] 实时性: 无（需提前获取全部任务）",
                     "  [-] 依赖性: 需要 Gurobi 商业许可证"]
        # [GA新增] 遗传算法策略特性评估
        elif strategy_name in ('ga', 'ga_oracle'):
            lines = ["  [+] 全局最优性: 较好（启发式近似最优）",
                     "  [+] 开源免费: 无需商业许可证，纯 Python 实现",
                     "  [+] 可扩展性: 超参数可调，适应不同规模",
                     "  [~] 求解时间: 中等（随规模线性增长）",
                     "  [-] 实时性: 无（同 Gurobi，需提前获取全部任务）",
                     "  [-] 最优性保证: 无（启发式，不保证全局最优）"]
        return "\n".join(lines)

    def _algo_conclusion(self, strategy_name):
        if strategy_name == 'nearest':
            return """
【结论】
1. 最近任务优先算法能快速响应，适合实时调度场景
2. 空驶距离短，车辆利用率较均衡

【改进建议】
1. 引入任务价值权重，升级为"距离-价值"综合评估
2. 加入车辆负载均衡机制，结合预测模型提前规划充电路径"""

        elif strategy_name == 'value':
            return """
【结论】
1. 效益优先算法有效提升总得分，资源流向高价值区域
2. 在资源有限时，能智能舍弃低效任务保证核心收益

【改进建议】
1. 引入"任务积压时长"权重，防止低价值任务被无限期搁置
2. 实现"拼单"功能（一次接多个顺路任务），提升满载率"""

        elif strategy_name in ('gurobi', 'gurobi_oracle'):
            return """
【结论】
1. Gurobi 给出全局最优解，是所有策略的理论上界
2. 总行驶距离最短，任务分配最均衡，适合离线批量调度

【改进建议】
1. 引入时间窗约束，将 deadline 纳入 MIP 模型
2. 超大规模问题（任务数 > 200）可考虑列生成分解求解"""

        # ================================================================
        # [GA新增] 遗传算法策略结论与改进建议
        # ================================================================
        elif strategy_name in ('ga', 'ga_oracle'):
            return """
【结论】
1. 遗传算法在无需 Gurobi 许可证的前提下取得了接近最优的调度方案
2. 精英保留 + 早停机制保证了结果的稳定性和收敛效率
3. 分配编码 + 贪心排序的组合有效降低搜索空间，提升收敛速度
4. 是 Gurobi 的开源替代，适合无商业许可证的生产环境

【改进建议】
1. 排列编码增强：同时优化任务分配和执行顺序（代价：搜索空间增大）
2. 适应度增强：加入 deadline 惩罚项，将按时交付率纳入优化目标
3. 混合策略（Memetic Algorithm）：GA 得到初解后用 2-opt 局部搜索进一步改善
4. 并行化：适应度评估可用 multiprocessing 并行，大规模场景下显著加速"""

        return ""

    def generate_report(self, strategy_name="nearest", filename="algorithm_report.txt"):
        self.collect_metrics()

        report = []
        report.append("=" * 80)
        report.append(f"新能源物流车队协同调度系统 - {strategy_name} 算法")
        report.append("详细运行报告")
        report.append("=" * 80)
        report.append(f"\n生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report.append(f"仿真时长: {self.sim.time} 时间步")
        report.append(f"实际运行时间: {time.time() - self.start_time:.2f} 秒")

        report.append("\n" + "=" * 80)
        report.append("一、算法说明")
        report.append("=" * 80)
        report.append(self._algo_description(strategy_name))

        report.append("\n" + "=" * 80)
        report.append("二、系统配置")
        report.append("=" * 80)
        from .. import config
        report.append(f"地图尺寸: {config.MAP_WIDTH} × {config.MAP_HEIGHT}")
        report.append(f"节点数量: {config.NUM_NODES}")
        report.append(f"车辆数量: {config.NUM_VEHICLES}")
        report.append(f"充电站数量: {config.NUM_STATIONS}")
        report.append(f"车辆速度: {config.SPEED} 单位/时间步")
        report.append(f"电池容量: {config.BATTERY_CAPACITY}")
        report.append(f"能耗率: {config.ENERGY_CONSUMPTION} 电量/单位距离")
        report.append(f"任务生成概率: {config.TASK_GENERATION_PROBABILITY}")

        report.append("\n" + "=" * 80)
        report.append("三、运行结果")
        report.append("=" * 80)
        report.append(f"最终得分: {self.sim.total_score:.2f}")
        report.append(
            f"任务完成率: {self.metrics['tasks_completed']}/{self.metrics['total_tasks_generated']}"
            f" ({self.metrics['tasks_completed'] / max(1, self.metrics['total_tasks_generated']) * 100:.1f}%)")
        report.append(f"任务超时数: {self.metrics['tasks_expired']}")
        report.append(f"平均完成时间: {self.metrics['average_completion_time']:.2f} 时间步")
        report.append(f"总行驶距离: {self.metrics['total_distance_traveled']:.2f} 单位")

        report.append("\n【任务完成情况统计】")
        if self.sim.completed_tasks:
            on_time = len([
                t for t in self.sim.completed_tasks
                if t.deadline and t.complete_time is not None
                and t.complete_time <= t.deadline
            ])
            report.append(f"  - 按时完成: {on_time}")
            report.append(f"  - 延迟完成: {len(self.sim.completed_tasks) - on_time}")
            times = [t.complete_time - t.create_time for t in self.sim.completed_tasks
                     if t.complete_time and t.create_time]
            if times:
                report.append(f"  - 最快完成: {min(times):.0f} 时间步")
                report.append(f"  - 最慢完成: {max(times):.0f} 时间步")
                report.append(f"  - 平均耗时: {sum(times) / len(times):.2f} 时间步")

        report.append("\n【车辆利用情况】")
        for util in self.metrics['vehicle_utilization']:
            report.append(f"  车辆 {util['vehicle_id']}:")
            report.append(f"    - 行驶距离: {util['distance']:.2f} 单位")
            report.append(f"    - 耗电量: {util['battery_used']:.2f}")
            report.append(f"    - 剩余电量: {util['final_battery_pct']}%")

        report.append("\n" + "=" * 80)
        report.append("四、性能分析")
        report.append("=" * 80)
        efficiency = self.sim.total_score / max(1, self.metrics['total_distance_traveled'])
        report.append(f"【效率指标】")
        report.append(f"  - 单位距离得分: {efficiency:.2f} 分/单位")
        avg_distance = self.metrics['total_distance_traveled'] / len(self.sim.vehicles)
        report.append(f"\n【资源利用率】")
        report.append(f"  - 平均每车行驶: {avg_distance:.2f} 单位")
        report.append(f"  - 车辆数量: {len(self.sim.vehicles)}")
        report.append(f"\n【算法特性评估】")
        report.append(self._algo_characteristics(strategy_name))

        report.append("\n" + "=" * 80)
        report.append("五、结论与建议")
        report.append("=" * 80)
        report.append(self._algo_conclusion(strategy_name))

        report.append("\n" + "=" * 80)
        report.append("报告结束")
        report.append("=" * 80)

        report_text = "\n".join(report)
        with open(filename, 'w', encoding='utf-8') as f:
            f.write(report_text)
        print(f"\n详细报告已保存至: {filename}")

        # ── 导出 JSON 供 compare_results.py 使用 ──────────────────────
        completed = self.sim.completed_tasks
        total_gen = self.metrics['total_tasks_generated']
        on_time = len([
            t for t in completed
            if t.deadline and t.complete_time is not None and t.complete_time <= t.deadline
        ])
        completion_times = [
            t.complete_time - t.create_time
            for t in completed if t.complete_time and t.create_time
        ]
        json_data = {
            "strategy": strategy_name,
            "total_score": round(self.sim.total_score, 2),
            "tasks_completed": self.metrics["tasks_completed"],
            "total_tasks_generated": total_gen,
            "task_completion_rate": round(
                self.metrics["tasks_completed"] / max(1, total_gen) * 100, 1),
            "tasks_expired": self.metrics["tasks_expired"],
            "total_distance": round(self.metrics["total_distance_traveled"], 2),
            "avg_distance_per_vehicle": round(
                self.metrics["total_distance_traveled"] / max(1, len(self.sim.vehicles)), 2),
            "average_completion_time": round(self.metrics["average_completion_time"], 2),
            "min_completion_time": round(min(completion_times), 1) if completion_times else 0,
            "max_completion_time": round(max(completion_times), 1) if completion_times else 0,
            "on_time_deliveries": on_time,
            "late_deliveries": len(completed) - on_time,
            "score_per_distance": round(
                self.sim.total_score / max(1, self.metrics["total_distance_traveled"]), 3),
            "vehicle_utilization": self.metrics["vehicle_utilization"],
            "simulation_steps": self.sim.time,
        }
        json_filename = f"{strategy_name}_report.json"
        with open(json_filename, 'w', encoding='utf-8') as jf:
            json.dump(json_data, jf, indent=2, ensure_ascii=False)
        print(f"JSON数据已保存至: {json_filename}")

        try:
            print("\n" + report_text)
        except UnicodeEncodeError:
            print(f"\n[报告摘要]")
            print(f"最终得分: {self.sim.total_score:.2f}")
            print(f"任务完成率: {self.metrics['tasks_completed']}/{self.metrics['total_tasks_generated']}")
            print(f"详细内容请查看文件: {filename}")

        return report_text
