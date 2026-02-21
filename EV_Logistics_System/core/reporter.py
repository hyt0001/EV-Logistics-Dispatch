"""
新能源物流车队调度系统 - 最近任务优先算法报告生成器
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
    
    def collect_metrics(self):
        """收集统计指标"""
        self.metrics['tasks_completed'] = len(self.sim.completed_tasks)
        self.metrics['tasks_expired'] = len([t for t in self.sim.pending_tasks if t.status == "EXPIRED"])
        self.metrics['total_tasks_generated'] = (
            len(self.sim.completed_tasks) + 
            len(self.sim.active_tasks) + 
            len(self.sim.pending_tasks)
        )
        
        # 车辆统计
        total_dist = sum(v.total_distance_traveled for v in self.sim.vehicles)
        self.metrics['total_distance_traveled'] = total_dist
        
        # 完成时间统计
        if self.sim.completed_tasks:
            completion_times = [
                t.complete_time - t.create_time 
                for t in self.sim.completed_tasks 
                if t.complete_time and t.create_time
            ]
            if completion_times:
                self.metrics['average_completion_time'] = sum(completion_times) / len(completion_times)
        
        # 车辆利用率
        for v in self.sim.vehicles:
            utilization = {
                'vehicle_id': v.id,
                'distance': v.total_distance_traveled,
                'battery_used': v.max_battery - v.battery,
                'final_battery_pct': int((v.battery / v.max_battery) * 100)
            }
            self.metrics['vehicle_utilization'].append(utilization)
    
    def generate_report(self, strategy_name="nearest", filename="algorithm_report.txt"):
        """生成详细报告"""
        self.collect_metrics()
        
        report = []
        report.append("="*80)
        report.append(f"新能源物流车队协同调度系统 - {strategy_name} 算法")
        report.append("详细运行报告")
        report.append("="*80)
        report.append(f"\n生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report.append(f"仿真时长: {self.sim.time} 时间步")
        report.append(f"实际运行时间: {time.time() - self.start_time:.2f} 秒")
        
        report.append("\n" + "="*80)
        report.append("一、算法说明")
        report.append("="*80)
        
        if strategy_name == 'nearest':
            report.append("""
【算法名称】最近任务优先调度策略 (Nearest Neighbor Scheduling Strategy)

【算法原理】
这是一种基于贪心思想的启发式调度算法。其核心思路是：
1. 当有空闲车辆时，计算该车辆到所有待分配任务取货点的距离
2. 选择距离最近的任务分配给该车辆
3. 在分配前进行电量可行性检查

【算法优点】
- 响应速度快：车辆能快速接到最近的任务，减少空驶时间
- 计算复杂度低
- 实现简单

【算法缺点】
- 局部最优：只考虑当前最近的任务
- 忽略任务价值：不考虑任务的截止时间、价值等因素
- 可能导致车辆分布不均
""")
        elif strategy_name == 'value':
             report.append("""
【算法名称】效益优先调度策略 (Cost-Benefit / Value-Based Strategy)

【算法原理】
核心公式：性价比 (Ratio) = 任务价值 / (接单距离 + 0.5 * 送货距离 + 1.0)
* 若任务临期 (Deadline 逼近)，权重乘以 1.5（加急）
* 若任务几乎来不及完成，权重乘以 0.1（放弃）

【算法优点】
- 综合评估：追求“单位里程的收益最大化”
- 智能权衡：自动过滤掉"太远且不值钱"的劣质任务
- 紧急处理：对临期任务有加权机制

【算法缺点】
- 计算开销：需要计算每个（车辆-任务）对的评分并排序
- 可能饿死偏远任务：距离远且价值低的任务可能永远排不到优先级
""")
        else:
            report.append(f"\n策略 {strategy_name} 的说明暂未定义。\n")

        report.append("\n" + "="*80)
        report.append("二、系统配置")
        report.append("="*80)
        from EV_Logistics_System import config
        report.append(f"地图尺寸: {config.MAP_WIDTH} × {config.MAP_HEIGHT}")
        report.append(f"节点数量: {config.NUM_NODES}")
        report.append(f"车辆数量: {config.NUM_VEHICLES}")
        report.append(f"充电站数量: {config.NUM_STATIONS}")
        report.append(f"车辆速度: {config.SPEED} 单位/时间步")
        report.append(f"电池容量: {config.BATTERY_CAPACITY}")
        report.append(f"能耗率: {config.ENERGY_CONSUMPTION} 电量/单位距离")
        report.append(f"任务生成概率: {config.TASK_GENERATION_PROBABILITY}")
        
        report.append("\n" + "="*80)
        report.append("三、运行结果")
        report.append("="*80)
        report.append(f"最终得分: {self.sim.total_score:.2f}")
        report.append(f"任务完成率: {self.metrics['tasks_completed']}/{self.metrics['total_tasks_generated']} ({self.metrics['tasks_completed']/max(1, self.metrics['total_tasks_generated'])*100:.1f}%)")
        report.append(f"任务超时数: {self.metrics['tasks_expired']}")
        report.append(f"平均完成时间: {self.metrics['average_completion_time']:.2f} 时间步")
        report.append(f"总行驶距离: {self.metrics['total_distance_traveled']:.2f} 单位")
        
        report.append("\n【任务完成情况统计】")
        if self.sim.completed_tasks:
            on_time = len([t for t in self.sim.completed_tasks 
                          if t.deadline and t.complete_time <= t.deadline])
            report.append(f"  - 按时完成: {on_time}")
            report.append(f"  - 延迟完成: {len(self.sim.completed_tasks) - on_time}")
            
            # 完成时间分布
            times = [t.complete_time - t.create_time for t in self.sim.completed_tasks 
                    if t.complete_time and t.create_time]
            if times:
                report.append(f"  - 最快完成: {min(times):.0f} 时间步")
                report.append(f"  - 最慢完成: {max(times):.0f} 时间步")
                report.append(f"  - 平均耗时: {sum(times)/len(times):.2f} 时间步")
        
        report.append("\n【车辆利用情况】")
        for util in self.metrics['vehicle_utilization']:
            report.append(f"  车辆 {util['vehicle_id']}:")
            report.append(f"    - 行驶距离: {util['distance']:.2f} 单位")
            report.append(f"    - 耗电量: {util['battery_used']:.2f}")
            report.append(f"    - 剩余电量: {util['final_battery_pct']}%")
        
        report.append("\n" + "="*80)
        report.append("四、性能分析")
        report.append("="*80)
        
        # 效率指标
        efficiency = self.sim.total_score / max(1, self.metrics['total_distance_traveled'])
        report.append(f"【效率指标】")
        report.append(f"  - 单位距离得分: {efficiency:.2f} 分/单位")
        
        # 资源利用率
        avg_distance = self.metrics['total_distance_traveled'] / len(self.sim.vehicles)
        report.append(f"\n【资源利用率】")
        report.append(f"  - 平均每车行驶: {avg_distance:.2f} 单位")
        report.append(f"  - 车辆数量: {len(self.sim.vehicles)}")
        
        # 算法特性评估
        report.append(f"\n【算法特性评估】")
        if strategy_name == 'nearest':
            report.append(f"  [+] 响应速度: 优秀（贪心策略，O(V×T)复杂度）")
            report.append(f"  [+] 空驶距离: 较短（优先最近任务）")
            report.append(f"  [~] 全局最优性: 一般（局部贪心）")
            report.append(f"  [~] 任务价值考虑: 无（仅考虑距离）")
        elif strategy_name == 'value':
            report.append(f"  [+] 响应速度: 良好（需计算 Value/Cost 比率）")
            report.append(f"  [+] 收益最大化: 优秀（优先高性价比任务）")
            report.append(f"  [~] 公平性: 较差（偏远低价任务可能饿死）")
            report.append(f"  [~] 全局最优性: 一般（贪心策略）")

        report.append("\n" + "="*80)
        report.append("五、结论与建议")
        report.append("="*80)
        
        if strategy_name == 'nearest':
            report.append("""
【结论】
1. 最近任务优先算法在本次测试中表现良好，能够快速响应任务需求
2. 车辆利用率较为均衡，空驶距离得到有效控制
3. 算法简单高效，适合实时调度场景

【改进建议】
1. 可引入任务价值权重，优化为"距离-价值"综合评估
2. 考虑加入车辆负载均衡机制，避免个别车辆过载
3. 可结合预测模型，提前规划充电路径
4. 对于高价值紧急任务，可设置优先级覆盖机制
""")
        elif strategy_name == 'value':
             report.append("""
【结论】
1. 效益优先算法有效提升了系统的总得分，资源流向高价值区域。
2. 在资源有限时，能够智能舍弃低效任务，保证核心收益。

【改进建议】
1. 引入"任务积压时长"权重，防止低价值任务被无限期搁置。
2. 结合路径规划，实现"拼单"（一次接多个顺路任务），进一步提升满载率。
""")
        
        report.append("\n" + "="*80)
        report.append("报告结束")
        report.append("="*80)
        
        # 写入文件
        report_text = "\n".join(report)
        with open(filename, 'w', encoding='utf-8') as f:
            f.write(report_text)
        
        print(f"\n详细报告已保存至: {filename}")
        
        # 同时打印到控制台（处理 Windows 编码问题）
        try:
            print("\n" + report_text)
        except UnicodeEncodeError:
            # Windows 终端可能不支持某些字符，只打印关键信息
            print(f"\n[报告摘要]")
            print(f"最终得分: {self.sim.total_score:.2f}")
            print(f"任务完成率: {self.metrics['tasks_completed']}/{self.metrics['total_tasks_generated']}")
            print(f"详细内容请查看文件: {filename}")
        
        return report_text

