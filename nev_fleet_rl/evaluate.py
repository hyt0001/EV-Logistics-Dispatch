"""
评估脚本（evaluate.py）。
"""

from __future__ import annotations

import json
import statistics as stats
import os
import sys
from typing import Dict, Tuple

try:
    import yaml
except Exception as exc:  # pragma: no cover
    raise RuntimeError("缺少 PyYAML，请先安装 yaml 依赖") from exc

import torch

from utils.logger_system import log_msg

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


def load_checkpoint(agent: PPOAgent, path: str) -> None:
    if not os.path.exists(path):
        raise FileNotFoundError(f"权重文件不存在: {path}")
    checkpoint = torch.load(path, map_location="cpu")
    agent.actor.load_state_dict(checkpoint["actor"])
    agent.critic.load_state_dict(checkpoint["critic"])


def evaluate(config: Dict, checkpoint_path: str) -> None:
    env = FleetEnv(config)
    agent = PPOAgent(env.observation_space.shape[0], env.action_space.shape[0], config)

    load_checkpoint(agent, checkpoint_path)
    agent.actor.eval()
    agent.critic.eval()

    max_episodes = int(config["max_episodes"])
    max_steps = int(config["max_steps"])
    eval_metrics_path = str(config.get("eval_metrics_path", "eval_metrics.jsonl"))

    os.makedirs(os.path.dirname(eval_metrics_path) or ".", exist_ok=True)

    rewards = []
    served_rates = []
    expired_counts = []
    avg_socs = []
    total_distances = []

    with open(eval_metrics_path, "a", encoding="utf-8") as f:
        for episode in range(max_episodes):
            state = _unwrap_reset(env.reset())
            episode_reward = 0.0
            step_count = 0
            done = False

            while not done and step_count < max_steps:
                # 确定性动作：直接使用 mu
                state_t = torch.tensor(state, dtype=torch.float32).unsqueeze(0)
                with torch.no_grad():
                    mu, _ = agent.actor(state_t)
                action = mu.squeeze(0).cpu().numpy()

                step_out = env.step(action)
                next_state, reward, done, info = _unwrap_step(step_out)
                state = next_state
                episode_reward += float(reward)
                step_count += 1

            total_distance = 0.0
            try:
                total_distance = sum(v.total_distance_traveled for v in env.vehicles)
            except Exception:
                total_distance = 0.0

            record = {
                "episode": episode,
                "reward": episode_reward,
                "steps": step_count,
                "served_rate": info.get("served_rate") if isinstance(info, dict) else None,
                "avg_soc": info.get("avg_soc") if isinstance(info, dict) else None,
                "expired": info.get("expired") if isinstance(info, dict) else None,
                "total_distance": total_distance,
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            rewards.append(record["reward"])
            if record["served_rate"] is not None:
                served_rates.append(record["served_rate"])
            if record["avg_soc"] is not None:
                avg_socs.append(record["avg_soc"])
            if record["expired"] is not None:
                expired_counts.append(record["expired"])
            total_distances.append(record["total_distance"])

    summary = {
        "episodes": max_episodes,
        "reward_mean": stats.mean(rewards) if rewards else 0.0,
        "reward_std": stats.pstdev(rewards) if len(rewards) > 1 else 0.0,
        "served_rate_mean": stats.mean(served_rates) if served_rates else 0.0,
        "expired_mean": stats.mean(expired_counts) if expired_counts else 0.0,
        "avg_soc_mean": stats.mean(avg_socs) if avg_socs else 0.0,
        "total_distance_mean": stats.mean(total_distances) if total_distances else 0.0,
    }
    summary_path = os.path.splitext(eval_metrics_path)[0] + "_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    log_msg("INFO", "evaluation_done", path=eval_metrics_path, episodes=max_episodes, summary=summary_path)


if __name__ == "__main__":
    cfg_path = "utils/config.yaml"
    checkpoint_path = "checkpoints/ppo_episode_10.pt"

    if len(sys.argv) >= 2:
        cfg_path = sys.argv[1]
    if len(sys.argv) >= 3:
        checkpoint_path = sys.argv[2]

    config = load_config(cfg_path)
    evaluate(config, checkpoint_path)
