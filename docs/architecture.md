针对广州大学城的新能源车队（NEV, New Energy Vehicles）调度任务，这是一个典型的**时空资源分配与多智能体（或中心化）强化学习问题**。相比于传统燃油车，新能源车调度的核心难点在于**电量约束（SOC, State of Charge）**和**充电站排队/耗时问题**。

为了高效推进你的项目，我为你制定了一个分为四个阶段的实施计划，并整理了工程所需的文件结构汇总与核心伪代码。

---

### 一、 整体实施计划

#### 第一阶段：环境与模拟器搭建 (Environment & Simulator)
强化学习依赖于与环境的交互，一个贴近现实的模拟器是成功的关键。
1. **地图与路网处理**：利用你现有的大学城地图数据（可用 `osmnx` 或 `networkx` 库），将大学城（小谷围岛）划分为离散的网格（Grid）或按兴趣点（POI）划分区域（如：中大区、华工区、广工区等）。计算各区域/节点间的距离和行驶时间矩阵。
2. **需求生成**：如果没有真实的打车订单数据，可以通过随机过程（如泊松过程）在各个节点生成虚拟订单，早晚高峰（如教学区到宿舍区、地铁站到学校）可设置更高的生成率。
3. **新能源车物理模型**：设定车辆属性（当前位置、状态[空闲/载客/充电/调度中]、当前电量 SOC、耗电速率、充电速率）。
4. **充电站模型**：在地图特定节点设置充电站（如大学城北、南地铁站附近），设定充电桩数量，模拟排队逻辑。

#### 第二阶段：强化学习 MDP 建模 (Markov Decision Process)
1. **状态空间 (State)**：
   * **全局时空特征**：当前时间戳（区分高峰平峰）、各个区域的实时订单需求分布。
   * **车队状态**：各个区域的空闲车辆数、各区域车辆的平均电量分布。
   * **充电站状态**：各充电站的空闲桩位数量、排队车辆数。
2. **动作空间 (Action)**：
   * **方案A（中心化动作-推荐）**：系统为每个区域输出一个目标调度向量（例如，决定从区域A调配几辆车到区域B，或派几辆车去充电站）。具体哪辆车执行，交由底层启发式规则（如匈牙利算法、贪心算法）去分配。
   * **方案B（多智能体动作）**：将每辆车视为一个 Agent，动作为选择下一个目标区域去寻客或去充电。
3. **奖励函数 (Reward)**：
   * $R = w_1 \cdot (\text{完成订单的收益}) - w_2 \cdot (\text{空驶与调度的距离/时间成本}) - w_3 \cdot (\text{电量耗尽的惩罚/拖车成本}) - w_4 \cdot (\text{订单流失惩罚})$。

#### 第三阶段：算法选择与开发 (Algorithm)
推荐使用基于 Actor-Critic 架构的算法：
* 若采用中心化决策：使用 **PPO (Proximal Policy Optimization)**。
* 若采用多智能体决策：使用 **MAPPO (Multi-Agent PPO)** 或 **QMIX**。

#### 第四阶段：训练、调优与可视化 (Training & Evaluation)
* 先在小规模车队（如10辆车）、短时间片段上跑通逻辑。
* 监控曲线：Reward 曲线、订单满足率（Service Rate）、空驶率、电量耗尽的车辆数。
* 对比基线（Baselines）：将你的 RL 策略与“随机调度”、“贪心调度（就近派单+低于20%电量去最近充电站）”进行对比。

---

### 二、 训练文件结构汇总

为了保证代码的可读性和可扩展性，建议采用以下模块化的项目结构：

```text
nev_fleet_rl/
├── data/                       # 数据文件夹
│   ├── university_city_map.graphml  # OSM 导出的路网图（建议使用 UTM 米制坐标；MapManager 会归一化到地图边界）
│   └── demand_history.csv      # 历史订单/模拟订单数据
├── env/                        # 模拟器环境文件夹
│   ├── __init__.py
│   ├── nev_env.py              # 遵循 OpenAI Gym/Gymnasium 接口的强化学习主环境
│   ├── vehicle.py              # 车辆类（记录位置、SOC、状态更新）
│   ├── charging_station.py     # 充电站类（桩位管理、排队逻辑）
│   ├── map_manager.py          # 地图与路由计算模块
│   └── order_dispatcher.py     # 底层派单逻辑（将RL宏观指令转化为微观车辆动作）
├── agent/                      # 强化学习算法模块
│   ├── __init__.py
│   ├── ppo.py                  # PPO算法实现
│   └── networks.py             # 神经网络结构（Actor 和 Critic 网络）
├── utils/                      # 工具类
│   ├── config.yaml             # 配置文件（学习率、车队规模、网格大小、电池容量等）
│   ├── logger.py               # 日志记录（TensorBoard/WandB 集成）
│   └── visualization.py        # 绘制派单热力图、收益曲线
├── train.py                    # 训练主脚本
└── evaluate.py                 # 测试与评估脚本
```

---

### 三、 核心伪代码 (Pseudocode)


这个项目结构非常清晰，是标准的深度强化学习（DRL）工程化架构。为了帮助你直接将这份计划转化为实际代码，我将针对每一个 `.py` 文件，为你梳理**编写思路**（它负责什么、有哪些核心逻辑）和**核心伪代码/代码框架**。

---

### 1） `env/` 模拟器环境文件夹

这里是整个工程最核心、工作量最大的部分（约占总体开发时间的60%），你需要在这里构建一个符合现实物理规律的小型“模拟世界”。

#### 1. `map_manager.py` (地图与路由计算模块)
* **编写思路**：负责加载大学城路网（`university_city_map.graphml`），将连续的**米制坐标** `(x, y)` 离散化为网格（Grid ID）。支持 `loc_a/loc_b` 既可以是网格 ID（`int`），也可以直接是坐标 `(x, y)`；优先使用路网最短路计算距离与路径，若 graphml 缺失/加载失败则自动回退为欧氏距离（MVP 兜底）。`time_of_day` 使用**仿真步数**表示，通过速度剖面（高峰/平峰）估计 ETA。
* **推荐配置项 + 示例**：
  - 必填：`map_width`, `map_height`, `grid_size`
  - 推荐显式传入：`graphml_path`, `use_graphml`, `steps_per_day`, `speed_m_per_step_offpeak`, `speed_m_per_step_peak`, `peak_periods`
  - 示例（字典）：
    ```python
    config = {
        "map_width": 7000.0,
        "map_height": 7000.0,
        "grid_size": 500.0,
        "graphml_path": "university_city_map.graphml",
        "use_graphml": True,
        "steps_per_day": 288,                  # 例如 1 步=5 分钟 -> 一天 288 步
        "speed_m_per_step_offpeak": 30.0,      # 平峰速度（米/步）
        "speed_m_per_step_peak": 20.0,         # 高峰速度（米/步）
        "peak_periods": [(7, 9), (17, 19)],    # 高峰时段（小时）
    }
    ```
* **伪代码**：
```python
import networkx as nx

class MapManager:
    def __init__(self, config):
        self.map_width = config["map_width"]
        self.map_height = config["map_height"]
        self.grid_size = config["grid_size"]
        # 尝试加载 graphml 路网（失败则回退欧氏距离）
        self.graphml_path = config.get("graphml_path", "university_city_map.graphml")
        self.use_graphml = config.get("use_graphml", True)
        self._load_graphml_if_possible()
         
    def get_distance(self, loc_a, loc_b):
        """查询两点/两网格间距离（米）。
        loc 支持 grid_id(int) 或 (x, y) 米制坐标。"""
        if self._graph_available:
            # 1) 将 loc 映射到坐标，再映射到最近路网节点
            # 2) 用最短路（边权=length）求距离，并带缓存
            return shortest_path_length
        # graphml 不可用：欧氏距离兜底
        return euclidean_distance

    def get_shortest_path_nodes(self, loc_a, loc_b):
        """返回最短路径节点序列（graphml 不可用则返回空列表）。"""
        return node_id_list_or_empty
         
    def get_eta(self, loc_a, loc_b, time_step):
        """根据仿真步数 time_step 估计 ETA（单位：步）。"""
        distance = self.get_distance(loc_a, loc_b)
        speed = self.get_avg_speed(time_step)  # 米/步
        return distance / speed

    def get_avg_speed(self, time_step):
        """根据仿真步数映射到一天中的小时，并按高峰/平峰返回速度（米/步）。"""
        return speed_m_per_step
         
    def get_grid_id(self, gps_location):
        """将米制坐标 (x, y) 映射到离散网格ID（0-based，row-major）。"""
        return grid_id
```

#### 2. `vehicle.py` (车辆类)
* **编写思路**：维护单辆车的状态机（固定 5 种）：`IDLE`(空闲)、`PICKUP`(接客中)、`DELIVERY`(送客中)、`DISPATCH`(空驶调度中)、`CHARGING`(充电中)。支持 `loc` 为 **网格 ID(int)** 或 **米制坐标 (x, y)**。移动逻辑基于 `MapManager.get_distance()` 计算剩余距离，按 `speed * dt` 推进，并按距离扣减电量（SOC）。实现中尽量兼容 `EV_Logistics_System/core/entities.py` 的 `Vehicle` 接口与字段，便于复用（`assign_task/set_path/next_hop/arrive_at_destination/charge/consume_energy` 等）。
* **伪代码**：
```python
class Vehicle:
    def __init__(self, vehicle_id, loc, max_battery, max_load, speed, energy_consumption):
        self.id = vehicle_id
        self.loc = loc                      # 网格ID或米制坐标(x,y)
        self.status = "IDLE"
        self.battery = max_battery          # 当前电量 (State of Charge)
        self.max_battery = max_battery
        self.capacity = max_load
        self.current_load = 0.0
        self.speed = speed                  # 米/步
        self.energy_consumption = energy_consumption  # SOC/米
        self.target_node = None
        self.distance_to_target = 0.0
         
    def move(self, dt, map_manager):
        """根据步长 dt 移动车辆，更新电量与位置，必要时切换状态"""
        if self.status in ["IDLE", "CHARGING"]: return
        if self.target_node is None: return
        if self.distance_to_target <= 0:
            self.distance_to_target = map_manager.get_distance(self.loc, self.target_node)
        distance_moved = self.speed * dt
        self._consume_battery(distance_moved)
        if distance_moved >= self.distance_to_target:
            self.loc = self.target_node
            self.status = "IDLE"
        else:
            self.distance_to_target -= distance_moved
             
    def _consume_battery(self, distance):
        """根据行驶距离扣减电量"""
        self.battery -= distance * self.energy_consumption
        if self.battery < 0: self.battery = 0 # 电量耗尽（抛锚）

    def __repr__(self):
        """示例: [车05 | SOC 80% | 状态 CHARGING | 位置 网格1]"""
        return f"[车{self.id:02d} | SOC {soc_pct}% | 状态 {self.status} | 位置 网格{self.loc}]"
```

#### 3. `charging_station.py` (充电站类)
* **编写思路**：管理充电桩资源与排队队列。充电站有固定的桩位上限，如果车辆到达时没空位，必须进入排队队列（Queue）。排队与充电统一使用 `CHARGING` 状态标记；充满后强制切换为 `IDLE` 并释放桩位。提供 `__repr__` 便于调试。
* **伪代码**：
```python
from collections import deque

class ChargingStation:
    def __init__(self, station_id, loc, num_plugs, charge_speed):
        self.id = station_id
        self.loc = loc
        self.num_plugs = num_plugs          # 充电桩数量
        self.charge_speed = charge_speed    # 充入电量速度
        self.queue = deque()                # 排队等待的车辆队列
        self.charging_vehicles = []         # 正在充电的车辆列表
         
    def step(self, dt):
        """环境每经过一个dt，更新站内车辆电量，处理排队逻辑"""
        # 1. 给正在充电的车充入电量
        for v in self.charging_vehicles:
            v.charge(self.charge_speed * dt)
            if v.battery >= v.max_battery:
                self.charging_vehicles.remove(v)
                v.status = "IDLE"
                 
        # 2. 如果有空桩位，从队列中叫号
        while len(self.charging_vehicles) < self.num_plugs and len(self.queue) > 0:
            next_v = self.queue.popleft()
            self.charging_vehicles.append(next_v)
            next_v.status = "CHARGING"

    def __repr__(self):
        """示例: [站02 | 位置 网格1 | 桩位 2 | 充电中 1 | 排队 3]"""
        return f"[站{self.id:02d} | 位置 网格{self.loc} | 桩位 {self.num_plugs} | 充电中 {len(self.charging_vehicles)} | 排队 {len(self.queue)}]"
```

#### 4. `order_dispatcher.py` (底层派单逻辑)
* **编写思路**：RL 输出的是**区域权重向量**（长度=网格数），该类将宏观偏好转为车辆-订单的微观匹配。过滤可用车辆（`IDLE` 且 `SOC > 0.15`），构建代价矩阵（距离成本 + 权重偏好），优先使用匈牙利算法匹配；若 `scipy` 不可用则回退到贪心匹配。
* **伪代码**：
```python
import scipy.optimize as opt

class OrderDispatcher:
    def __init__(self, map_manager, soc_min=0.15, use_hungarian=True):
        self.map_manager = map_manager
        self.soc_min = soc_min
        self.use_hungarian = use_hungarian
        
    def dispatch(self, macro_action, vehicles, orders):
        """
        根据 RL action 指导派单。
        macro_action 是区域权重向量（长度=网格数）。
        """
        assignments = {}
        # 1. 过滤出可用车辆 (IDLE 状态，且 SOC > 最低阈值)
        available_vehicles =[v for v in vehicles if v.status == "IDLE" and v.battery / v.max_battery > self.soc_min]
        
        # 2. 计算订单与车辆的代价矩阵 (距离 + RL策略权重调整)
        cost_matrix = self._build_cost_matrix(available_vehicles, orders, macro_action)
        
        # 3. 匈牙利算法进行最佳匹配
        if scipy_available and self.use_hungarian:
            row_ind, col_ind = opt.linear_sum_assignment(cost_matrix)
            for i, j in zip(row_ind, col_ind):
                assignments[available_vehicles[i].id] = orders[j]
        else:
            assignments = greedy_match(available_vehicles, orders, cost_matrix)
        
        return assignments
```

#### 5. `nev_env.py` (遵循 OpenAI Gym 的核心环境)
* **编写思路**：作为强化学习入口，把 `MapManager/Vehicle/ChargingStation/OrderDispatcher` 拼接起来。核心实现 `reset()`（重置世界）和 `step()`（接收动作、推进时间、返回状态与奖励）。**状态向量为固定维度统计量**（时间归一化 + 全局需求/车辆/电量统计）；**动作空间维度=网格数**（区域权重向量）。订单生成使用 `Task`，每步按 `task_generation_prob` 生成；Reward 包含收益、能耗成本、订单流失惩罚、抛锚惩罚（有默认权重，可通过配置覆盖）。`dt` 与 `max_time` 控制仿真步长与总步数。
* **伪代码**：
```python
import gym
import numpy as np

class FleetEnv(gym.Env):
    def __init__(self, config):
        super(FleetEnv, self).__init__()
        self.map_manager = MapManager(config)
        self.vehicles =[Vehicle(i, ...) for i in range(config['num_vehicles'])]
        self.stations = [ChargingStation(...)]
        self.dispatcher = OrderDispatcher(self.map_manager)
        
        # 定义状态空间（固定维度统计量）
        self.observation_space = gym.spaces.Box(low=0, high=1, shape=(config['state_dim'],))
        # 动作空间（区域权重向量，长度=网格数）
        self.action_space = gym.spaces.Box(low=-1, high=1, shape=(num_grids,))

    def reset(self):
        self.time = 0
        # 重置所有车辆和充电站状态...
        return self._get_state()

    def step(self, action):
        # 1. 生成当前时间步的需求(订单)
        current_orders = self._generate_orders(self.time)
        
        # 2. 调用 dispatcher 进行微观派单和充电调度
        assignments = self.dispatcher.dispatch(action, self.vehicles, current_orders)
        
        # 3. 时间步推进 (由 dt 控制)
        for v in self.vehicles:
            if assignments.get(v.id):
                v.target_node = assignments.get(v.id).location
                v.status = "DISPATCH"
            v.move(dt=5, self.map_manager)
            
        for s in self.stations:
            s.step(dt=5)
            
        self.time += dt
        
        # 4. 计算 Reward (收益 - 电耗成本 - 订单流失惩罚 - 电量抛锚惩罚)
        reward = self._calculate_reward()
        done = self.time >= self.max_time
        info = {"served_rate": ..., "avg_soc": ...}
        
        return self._get_state(), reward, done, info
        
    def _get_state(self):
        """固定维度统计量：时间归一化 + 全局需求/车辆/电量统计"""
        pass 
```

---

### 2） `agent/` 强化学习算法模块

#### 1. `networks.py` (神经网络结构)
* **编写思路**：Actor负责根据状态输出动作（决定调度），Critic负责评估当前状态的价值（计算V值，用于PPO计算优势函数）。
* **伪代码**：
```python
import torch
import torch.nn as nn

class Actor(nn.Module):
    def __init__(self, state_dim, action_dim):
        super(Actor, self).__init__()
        self.net = nn.Sequential(
            nn.Linear(state_dim, 256),
            nn.ReLU(),
            nn.Linear(256, 128),
            nn.ReLU()
        )
        self.mu_head = nn.Linear(128, action_dim) # 输出均值
        self.sigma_head = nn.Linear(128, action_dim) # 输出标准差

    def forward(self, state):
        x = self.net(state)
        mu = torch.tanh(self.mu_head(x)) # 将动作限制在 [-1, 1]
        sigma = torch.nn.functional.softplus(self.sigma_head(x)) + 1e-5
        return mu, sigma

class Critic(nn.Module):
    def __init__(self, state_dim):
        super(Critic, self).__init__()
        self.net = nn.Sequential(
            nn.Linear(state_dim, 256),
            nn.ReLU(),
            nn.Linear(256, 1) # 输出状态价值 V(s)
        )

    def forward(self, state):
        return self.net(state)
```

#### 2. `ppo.py` (PPO算法实现)
* **编写思路**：实现经典 PPO-Clip 算法，包含经验回放池（Buffer），动作采样，以及用 Surrogate Loss 和 Value Loss 更新网络。
* **伪代码**：
```python
from torch.distributions import Normal

class RolloutBuffer:
    # 存放 state, action, reward, next_state, log_prob 等
    pass

class PPOAgent:
    def __init__(self, state_dim, action_dim, config):
        self.actor = Actor(state_dim, action_dim)
        self.critic = Critic(state_dim)
        self.optimizer = torch.optim.Adam(...)
        self.buffer = RolloutBuffer()
        
    def select_action(self, state):
        """用 Actor 网络输出分布，进行采样以探索"""
        state = torch.FloatTensor(state)
        mu, sigma = self.actor(state)
        dist = Normal(mu, sigma)
        action = dist.sample()
        log_prob = dist.log_prob(action).sum(-1)
        value = self.critic(state).squeeze(-1)
        return action.detach().numpy(), log_prob.detach(), value.detach()
        
    def update(self):
        """取出Buffer中的数据，计算Advantage，多次迭代更新Actor和Critic"""
        states, actions, rewards, ... = self.buffer.get_data()
        
        # PPO 核心截断损失计算
        for _ in range(self.k_epochs):
            # ... 计算 GAE (Generalized Advantage Estimation)
            # ... 计算 ratio = exp(new_log_prob - old_log_prob)
            # ... surr1 = ratio * adv
            # ... surr2 = clamp(ratio, 1-eps, 1+eps) * adv
            # ... actor_loss = -min(surr1, surr2).mean()
            # ... critic_loss = MSE(V_pred, Returns)
            # ... entropy = dist.entropy().sum(-1).mean()
            
            # 反向传播与优化
            loss = actor_loss + 0.5 * critic_loss - entropy_coef * entropy
            self.optimizer.zero_grad()
            loss.backward()
            self.optimizer.step()
            
        self.buffer.clear()
```

---

### 3） 主程序与工具 (`train.py`, `evaluate.py`, `utils/`)

#### 1. `train.py` (训练主脚本)
* **编写思路**：负责串联所有模块。将配置参数加载后，实例化环境和Agent，然后通过大循环不断采集数据并训练。
* **伪代码**：
```python
import yaml
from env.nev_env import FleetEnv
from agent.ppo import PPOAgent
from utils.logger import Logger

def train():
    with open("utils/config.yaml", "r") as f:
        config = yaml.safe_load(f)
        
    env = FleetEnv(config)
    agent = PPOAgent(env.observation_space.shape[0], env.action_space.shape[0], config)
    
    for episode in range(config['max_episodes']):
        state = env.reset()
        episode_reward = 0
        
        while not done:
            action, log_prob, val = agent.select_action(state)
            next_state, reward, done, info = env.step(action)
            
            agent.buffer.store(state, action, reward, next_state, log_prob, val, done)
            state = next_state
            episode_reward += reward

            if agent.buffer.size() >= config['update_timestep']:
                agent.update()
        
        if agent.buffer.size() > 0:
            agent.update()

        # 记录训练指标（JSON Lines）
        log_json("train_episode", {
            "episode": episode,
            "reward": episode_reward,
            "steps": step_count,
            "served_rate": info.get("served_rate"),
            "avg_soc": info.get("avg_soc"),
        })
        
        if (episode + 1) % config['save_freq'] == 0:
            torch.save({
                "actor": agent.actor.state_dict(),
                "critic": agent.critic.state_dict(),
                "optimizer": agent.optimizer.state_dict(),
                "config": config,
            }, f"{config['checkpoint_dir']}/ppo_episode_{episode+1}.pt")

if __name__ == "__main__":
    train()
```

#### 2. `evaluate.py` (评估脚本)
* **编写思路**：加载训练好的 `.pt` 权重。关键区别在于：评估时不进行探索，直接取高斯分布的均值（`mu`）作为动作，以观测其真正的调度能力。读取 `utils/config.yaml` 与训练保持一致，按 `max_episodes + max_steps` 运行评估，并输出 `eval_metrics.jsonl`（JSON Lines）。
* **伪代码**：
```python
def evaluate(model_path):
    env = FleetEnv(config)
    agent.load(model_path)
    
    state = env.reset()
    while not done:
        # 评估时不采样，直接使用确定性动作 (Determinism)
        mu, _ = agent.actor(torch.FloatTensor(state))
        action = mu.detach().numpy() 
        next_state, reward, done, info = env.step(action)
        # 记录每一步的数据用于作图...
        
    visualize_simulation_results() # 画出接单热力图、充电桩排队柱状图等
```
补充说明（基于当前实现）：
- 评估指标输出到 `eval_metrics.jsonl`（字段：`episode/reward/steps/served_rate/avg_soc/expired`）

### 给你的额外建议：
1. **优先写通 Baseline**：在开始手写复杂的 PPO 前，可以在 `evaluate.py` 写死一个“规则派单”（如：有单就近接，电量低于20%强制去最近充电站），测通整个 `env` 模块的代码并抓取 Baseline 分数。
2. **调试神技——日志打印**：在 `vehicle.py` 中写好魔术方法 `__repr__`，打印 `[车05 | SOC 80% | 状态 CHARGING | 位置 网格1]`，这样在跑 `train.py` 报错时你能迅速搞明白是哪个规则没设计对。
   
### 五、 给你的一些落地建议

1. **先简化，再复杂**：初始版本**不要**把所有路口红绿灯和复杂交通流加进去。将大学城划分为10-20个大网格（如：大学城北亭村、大学城南区等），车辆在网格间转移假设为恒定时间。跑通 RL 之后，再去引入 `osmnx` 精细计算每条路的通行时间。
2. **处理“动作空间维度变化”的难点**：如果你采取中心化控制，随着车辆总数变多，动作空间会爆炸。所以强烈建议把动作定义为**网格到网格的调度概率分布**（连续动作空间，用 PPO 输出），然后再用底层脚本把实体车辆按概率分布指派过去。
3. **电量耗尽惩罚**：在强化学习中，如果电量耗尽的惩罚太大，Agent可能会学到“所有的车哪也不去，全部去充电站趴着”的次优策略（Lazy Policy）。因此，成功接单的Reward（正向激励）必须足够大，激励Agent在有电的情况下勇敢去接单。
