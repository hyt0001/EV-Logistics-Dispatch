import random
from .entities import Task  # 引入 Task 类，任务生成时需要用到


def get_all_tasks():
    """
    生成所有任务的函数
    :return: 任务列表
    """
    all_tasks = []

    # 假设我们生成 20 个任务，你可以根据需要调整生成的数量
    for _ in range(20):
        task_id = len(all_tasks) + 1
        pickup = random.choice(list(range(10)))  # 假设有 10 个节点
        delivery = random.choice(list(range(10)))

        while pickup == delivery:  # 确保取货和送货节点不一样
            delivery = random.choice(list(range(10)))

        weight = random.uniform(1, 50)  # 随机权重
        dist = random.uniform(5, 50)  # 假设一个最大距离
        deadline = 1000 + dist / 1.2  # 计算任务的截止时间，假设每单位距离 1.2 的时间

        task = Task(task_id, 0, pickup, delivery, weight, deadline=deadline)
        all_tasks.append(task)

    return all_tasks