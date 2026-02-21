# 全局配置参数 - 小规模测试版本 (Default)

# 地图设置
MAP_WIDTH = 100
MAP_HEIGHT = 100
NUM_NODES = 10  # 减少到10个节点，让路径更清晰
CONNECTION_RADIUS = 50  # 增大连接半径，确保连通

# 车辆设置
NUM_VEHICLES = 3  # 3辆车（小规模测试）
BATTERY_CAPACITY = 300.0  # 适当的电池容量
MAX_LOAD = 50.0
SPEED = 1.2  # 慢速移动，便于观察完整路径
ENERGY_CONSUMPTION = 0.3

# 充电站设置
NUM_STATIONS = 1  # 1个充电站（小规模测试）
CHARGING_SPEED = 15.0

# 任务设置
TOTAL_SIMULATION_TIME = 1000
TASK_GENERATION_PROBABILITY = 0.1  # 降低任务生成频率，避免过载
