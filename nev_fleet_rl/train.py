"""
训练主脚本（train.py）。
"""

from __future__ import annotations

import json
import os
import sys
from typing import Dict, Tuple

try:
    import yaml
except Exception as exc:  # pragma: no cover
    raise RuntimeError("缺少 PyYAML，请先安装 yaml 依赖") from exc

import numpy as np
import torch

from utils.logger_system import log_json, log_msg

from nev_fleet_rl.env.nev_env import FleetEnv
from nev_fleet_rl.agent.ppo import PPOAgent


def load_config(path: str) -> Dict:
    if not os.path.exists(path):
        raise FileNotFoundError(f"配置文件不存在: {path}")
    with open(path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    if not isinstance(config, dict):
        raise ValueError("配置文件必须为字典结构")
    return config


def _unwrap_reset(state):
    if isinstance(state, tuple):
        return state[0]
    return state


def _unwrap_step(step_out) -> Tuple:
    if len(step_out) == 5:
        obs, reward, done, truncated, info = step_out
        done = bool(done or truncated)
        return obs, reward, done, info
    return step_out


def train(config: Dict) -> None:
    env = FleetEnv(config)
    agent = PPOAgent(env.observation_space.shape[0], env.action_space.shape[0], config)

    max_episodes = int(config["max_episodes"])
    max_steps = int(config["max_steps"])
    update_timestep = int(config.get("update_timestep", max_steps))
    save_freq = int(config.get("save_freq", 10))
    checkpoint_dir = str(config.get("checkpoint_dir", "checkpoints"))

    os.makedirs(checkpoint_dir, exist_ok=True)

    for episode in range(max_episodes):
        state = _unwrap_reset(env.reset())
        episode_reward = 0.0
        step_count = 0

        done = False
        while not done and step_count < max_steps:
            action, log_prob, val = agent.select_action(state)
            step_out = env.step(action)
            next_state, reward, done, info = _unwrap_step(step_out)

            agent.buffer.store(state, action, reward, next_state, log_prob, val, done)

            state = next_state
            episode_reward += float(reward)
            step_count += 1

            if agent.buffer.size() >= update_timestep:
                agent.update()

        # 回合结束后若仍有数据，进行一次更新
        if agent.buffer.size() > 0:
            agent.update()

        log_json(
            event="train_episode",
            payload={
                "episode": episode,
                "reward": episode_reward,
                "steps": step_count,
                "served_rate": info.get("served_rate") if isinstance(info, dict) else None,
                "avg_soc": info.get("avg_soc") if isinstance(info, dict) else None,
            },
        )

        if (episode + 1) % save_freq == 0:
            save_path = os.path.join(checkpoint_dir, f"ppo_episode_{episode+1}.pt")
            torch.save(
                {
                    "actor": agent.actor.state_dict(),
                    "critic": agent.critic.state_dict(),
                    "optimizer": agent.optimizer.state_dict(),
                    "config": config,
                },
                save_path,
            )
            log_msg("INFO", "checkpoint_saved", path=save_path)


if __name__ == "__main__":
    cfg_path = "utils/config.yaml"
    if len(sys.argv) > 1:
        cfg_path = sys.argv[1]
    config = load_config(cfg_path)
    train(config)

