"""
测试 EV_Logistics_System 的性价比优先动作选择。
"""

from EV_Logistics_System.rl_env import LogisticsEnv
from EV_Logistics_System.core.entities import Task


def test_cost_benefit_action_valid():
    """有可行任务时应返回合法动作。"""
    env = LogisticsEnv(max_tasks=3, max_steps=10, seed=1, graphml_path=None)
    env.reset(seed=1)
    node_ids = list(env.graph.nodes.keys())
    task = Task(
        task_id=1,
        create_time=env.time,
        location=node_ids[0],
        delivery_node_id=node_ids[1],
        weight=1.0,
        deadline=env.time + 50,
        value=10.0,
    )
    env.pending_tasks = [task]

    action = env.select_cost_benefit_action()
    assert 0 <= action < env.action_space.n

    env._build_action_mask()
    assert env._action_mask[action]


def test_cost_benefit_action_no_tasks():
    """无任务时应返回可执行的兜底动作。"""
    env = LogisticsEnv(max_tasks=3, max_steps=10, seed=2, graphml_path=None)
    env.reset(seed=2)
    env.pending_tasks = []

    action = env.select_cost_benefit_action()
    env._build_action_mask()
    assert env._action_mask[action]
