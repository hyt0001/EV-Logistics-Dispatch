# 新能源物流车队调度系统 - Pygame 可视化使用指南

## 📋 目录
1. [安装依赖](#安装依赖)
2. [快速开始](#快速开始)
3. [可视化界面说明](#可视化界面说明)
4. [运行模式](#运行模式)
5. [参数配置](#参数配置)

## 🔧 安装依赖

```bash
# 安装 pygame
python -m pip install pygame

# 如果已经安装其他依赖
python -m pip install networkx matplotlib numpy
```

## 🚀 快速开始

### 1. 基础运行（使用 Pygame 可视化）

```bash
python run.py run --strategy nearest --pygame
```

### 2. 无可视化运行（仅统计结果）

```bash
python run.py run --strategy nearest --noviz
```

### 3. 自定义仿真步数

```bash
python run.py run --strategy nearest --pygame --steps 1000
```

### 4. 运行完整基准测试

```bash
python run.py benchmark
```

## 🎨 可视化界面说明

### Pygame 窗口布局

```
┌────────────────────────────────────────────────────────────┐
│  [地图区域 - 显示道路网络、车辆、任务、充电站]                │
│                                                            │
│                                         [图例]             │
│                                         ■ 取货点           │
│                                         ○ 送货点           │
│                                         ■ 行驶车辆         │
│                                         ■ 空闲车辆         │
│                                         ■ 充电车辆         │
│                                         ● 充电站           │
├────────────────────────────────────────────────────────────┤
│  【最近任务优先算法】实时状态                              │
│  ⏱ 时间: XXX  |  🏆 总分: XXX  |  🚚 车辆数: X           │
│  📋 待处理: X  |  🔄 进行中: X  |  ✅ 已完成: X           │
│  💤 空闲: X  |  🚗 行驶: X  |  ⚡ 充电: X                 │
└────────────────────────────────────────────────────────────┘
```

### 视觉元素说明


| 元素 | 描述 |
|------|------|
| **灰色细线** | 道路网络 |
| **蓝色虚线** | 车辆规划路径 |
| **绿色五角星** | 任务取货点 |
| **红色圆圈** | 任务送货点 |
| **蓝色方块** | 正在行驶的车辆 |
| **紫色方块** | 空闲车辆 |
| **黄色方块** | 正在充电的车辆 |
| **橙色方块** | 排队等待充电的车辆 |
| **橙色圆点** | 充电站（带队列长度显示）|
| **灰色圆点** | 普通节点（带编号）|

### 车辆信息显示

每辆车上方显示：
- `V{id}:{battery}%` - 车辆ID和当前电量百分比

### 充电站信息显示

充电站下方显示：
- `S{id} Q:{queue_length}` - 充电站ID和排队车辆数

## 🎮 操作说明

### 键盘控制

- **ESC** 或 **Q**: 退出仿真
- **关闭窗口**: 停止仿真

### 自动运行

仿真会自动运行，无需手动控制。您可以实时观察：
- 车辆如何选择最近的任务
- 车辆如何沿着规划路径移动
- 车辆如何判断电量并前往充电站
- 充电站的排队情况

## 📊 运行模式

### Mode 1: 单策略测试（run）

```bash
python run.py run --strategy nearest --pygame --steps 500
```

**参数说明：**
- `--strategy`: 调度策略
  - `nearest`: 最近任务优先
  - `value`: 效益优先
- `--pygame`: 使用 Pygame 可视化
- `--noviz`: 禁用可视化（仅统计）
- `--steps`: 仿真时间步数（默认500）

**输出：**
- 实时可视化窗口（如果启用）
- 终端统计信息
- 自动生成算法报告：`algorithm_report.txt`

### Mode 2: 基准测试（benchmark）

```bash
python run.py benchmark
```

**功能：**
1. 对比 **遗传算法（全局最优）** vs **贪心策略**
2. 测试多种调度策略（nearest、value）
3. 生成性能对比图表

## ⚙️ 参数配置

### 修改仿真规模

编辑 `EV_Logistics_System/config.py`:

```python
# 小规模测试
NUM_VEHICLES = 3          # 车辆数量
NUM_NODES = 10            # 地图节点数
NUM_STATIONS = 1          # 充电站数量

# 中等规模
NUM_VEHICLES = 5
NUM_NODES = 20
NUM_STATIONS = 2

# 大规模
NUM_VEHICLES = 10
NUM_NODES = 50
NUM_STATIONS = 5
```

### 调整任务生成频率

```python
TASK_GENERATION_PROBABILITY = 0.05  # 每步生成任务的概率
```

### 修改车辆参数

```python
BATTERY_CAPACITY = 300.0      # 电池容量
ENERGY_CONSUMPTION = 0.5      # 单位距离耗电
SPEED = 1.0                   # 移动速度
LOAD_CAPACITY = 100.0         # 载重上限
```

### 调整充电参数

```python
CHARGING_SPEED = 20.0         # 每时间步充电量
STATION_CAPACITY = 2          # 充电站容量（同时充电车数）
```

## 📈 结果分析

### 算法报告

运行完成后自动生成 `algorithm_report.txt`，包含：

1. **算法说明** - 原理、优缺点、适用场景
2. **系统配置** - 详细参数设置
3. **运行结果** - 得分、完成率、行驶距离
4. **性能分析** - 效率指标、资源利用率
5. **结论与建议** - 优化方向、对比建议

### 关键指标

| 指标 | 说明 |
|------|------|
| **最终得分** | 总体表现评分 |
| **任务完成率** | 完成任务数/总任务数 |
| **平均完成时间** | 从任务生成到完成的平均时长 |
| **总行驶距离** | 所有车辆累计行驶距离 |
| **单位距离得分** | 效率指标（分/距离） |

## 🔍 常见问题

### Q1: 车辆为什么不动？

**可能原因：**
- 没有生成任务（概率问题）
- 车辆电量不足且正在前往充电站
- 所有任务都无法在电量范围内完成

**解决方法：**
- 增加 `TASK_GENERATION_PROBABILITY`
- 减小地图规模（`NUM_NODES`）
- 增加车辆电池容量（`BATTERY_CAPACITY`）

### Q2: 所有车辆都在充电？

**可能原因：**
- 能耗过高（`ENERGY_CONSUMPTION` 太大）
- 充电站容量不足（`STATION_CAPACITY` 太小）

**解决方法：**
- 降低能耗率
- 增加充电站数量或容量
- 提高充电速度（`CHARGING_SPEED`）

### Q3: Pygame 窗口显示不完整？

**解决方法：**
- 修改窗口尺寸：`pygame_viewer.py` 中 `width=1000, height=800`
- 调整 DPI 缩放（Windows 设置）

### Q4: 如何对比不同策略？

```bash
# 运行基准测试模式
python run.py benchmark
```

这会自动运行所有策略并生成对比图表。

## 🎯 推荐测试流程

### 1. 小规模快速测试

```bash
# config.py 设置: NUM_VEHICLES=3, NUM_NODES=10
python run.py run --strategy nearest --pygame --steps 300
```

### 2. 中等规模性能测试

```bash
# config.py 设置: NUM_VEHICLES=5, NUM_NODES=20
python run.py run --strategy nearest --pygame --steps 500
```

### 3. 大规模无可视化测试

```bash
# config.py 设置: NUM_VEHICLES=10, NUM_NODES=50
python run.py run --strategy nearest --noviz --steps 1000
```

### 4. 完整基准对比

```bash
python run.py benchmark
```

## 📚 进阶使用

### 自定义调度策略

1. 在 `EV_Logistics_System/core/strategies.py` 中创建新策略类
2. 继承 `BaseScheduler`
3. 实现 `assign_tasks()` 方法
4. 在 `run.py` 中注册新策略

### 导出仿真数据

修改 `run.py`，在仿真结束后添加：

```python
import json

# 导出任务数据
with open('tasks.json', 'w') as f:
    json.dump([{
        'id': t.id,
        'create_time': t.create_time,
        'complete_time': t.complete_time,
        'location': t.location,
        'delivery': t.delivery_node_id
    } for t in sim.completed_tasks], f, indent=2)
```

## 🏆 评分标准参考

根据您的作业要求：

| 项目 | 分数 | 实现要点 |
|------|------|----------|
| **完成分** (50分) | ✅ | 完整的仿真系统、多策略实现 |
| **难度分** (40分) | ✅ | 图结构、复杂调度逻辑、充电排队 |
| **主观分** (10分) | ✅ | Pygame 可视化、详细报告 |
| **附加分** (20分) | ✅ | 遗传算法优化、对比分析 |

---

**祝您的大作业取得满分！** 🎉

