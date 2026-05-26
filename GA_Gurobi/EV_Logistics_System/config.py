# 鍏ㄥ眬閰嶇疆鍙傛暟 - 灏忚妯℃祴璇曠増鏈?(Default)

# 鍦板浘璁剧疆
MAP_WIDTH = 100
MAP_HEIGHT = 100
NUM_NODES = 10  # 鍑忓皯鍒?0涓妭鐐癸紝璁╄矾寰勬洿娓呮櫚
CONNECTION_RADIUS = 50  # 澧炲ぇ杩炴帴鍗婂緞锛岀‘淇濊繛閫?

# 杞﹁締璁剧疆
NUM_VEHICLES = 3  # 3杈嗚溅锛堝皬瑙勬ā娴嬭瘯锛?
BATTERY_CAPACITY = 300.0  # 閫傚綋鐨勭數姹犲閲?
MAX_LOAD = 50.0
SPEED = 1.2  # 鎱㈤€熺Щ鍔紝渚夸簬瑙傚療瀹屾暣璺緞
ENERGY_CONSUMPTION = 0.3

# 鍏呯數绔欒缃?
NUM_STATIONS = 1  # 1涓厖鐢电珯锛堝皬瑙勬ā娴嬭瘯锛?
CHARGING_SPEED = 15.0

# 浠诲姟璁剧疆
TOTAL_SIMULATION_TIME = 1000
TASK_GENERATION_PROBABILITY = 0.1  # 闄嶄綆浠诲姟鐢熸垚棰戠巼锛岄伩鍏嶈繃杞?

# Shared static candidate cap (used by both Gurobi and GA filtering).
STATIC_MAX_TASKS_PER_VEHICLE = 20
