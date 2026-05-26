"""
同环境（广州大学城地图）对比脚本：
1) 运行 EV_Logistics_System 的性价比优先策略（OSM 模式）
2) 运行 nev_fleet_rl 的 PPO 策略
3) 输出 eval_metrics.jsonl 与对比图
"""

import argparse
import json
import os
from pathlib import Path
from statistics import mean, pstdev
from typing import Dict, List
import sys

try:
    sys.path.append(str(Path(__file__).resolve().parents[1]))
    from utils.logger_system import log_msg
except Exception:
    def log_msg(level: str, event: str, **kwargs):
        text = " ".join([f"{k}={v}" for k, v in kwargs.items()])
        print(f"[{level}] {event} {text}")

from EV_Logistics_System import config as ev_config
from EV_Logistics_System import config_osm as ev_config_osm
from EV_Logistics_System.rl_env import LogisticsEnv


def load_rl_config(path: str) -> Dict:
    """
    读取 RL 配置文件并返回字典。
    """
    try:
        import yaml
    except Exception as exc:
        raise RuntimeError("缺少 PyYAML，无法读取 utils/config.yaml") from exc
    if not os.path.exists(path):
        raise FileNotFoundError("配置文件不存在: {}".format(path))
    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    if not isinstance(cfg, dict):
        raise ValueError("配置文件解析失败")
    return cfg


def apply_ev_config_from_rl(rl_cfg: Dict, graphml_path: str, max_steps: int) -> None:
    """
    将 EV_Logistics_System 的配置与 RL 配置对齐（同地图 + 关键参数对齐）。
    """
    for name in dir(ev_config_osm):
        if name.isupper():
            setattr(ev_config, name, getattr(ev_config_osm, name))

    ev_config.OSM_GRAPHML_PATH = graphml_path
    ev_config.MAP_WIDTH = float(rl_cfg.get("map_width", ev_config.MAP_WIDTH))
    ev_config.MAP_HEIGHT = float(rl_cfg.get("map_height", ev_config.MAP_HEIGHT))
    ev_config.NUM_VEHICLES = int(rl_cfg.get("num_vehicles", ev_config.NUM_VEHICLES))
    ev_config.NUM_STATIONS = int(rl_cfg.get("num_stations", ev_config.NUM_STATIONS))
    ev_config.SPEED = float(rl_cfg.get("speed", ev_config.SPEED))
    ev_config.BATTERY_CAPACITY = float(rl_cfg.get("battery_capacity", ev_config.BATTERY_CAPACITY))
    ev_config.ENERGY_CONSUMPTION = float(rl_cfg.get("energy_consumption", ev_config.ENERGY_CONSUMPTION))
    ev_config.CHARGING_SPEED = float(rl_cfg.get("charging_speed", ev_config.CHARGING_SPEED))
    ev_config.TASK_GENERATION_PROBABILITY = float(
        rl_cfg.get("task_generation_prob", ev_config.TASK_GENERATION_PROBABILITY)
    )
    ev_config.TOTAL_SIMULATION_TIME = int(max_steps)
    ev_config.MAX_LOAD = float(rl_cfg.get("max_load", ev_config.MAX_LOAD))


def _unwrap_reset(obs):
    """
    兼容 gymnasium reset 返回值。
    """
    return obs[0] if isinstance(obs, tuple) else obs


def _unwrap_step(step_out):
    """
    兼容 gym/gymnasium step 返回值。
    """
    if isinstance(step_out, tuple) and len(step_out) == 5:
        obs, reward, done, truncated, info = step_out
        return obs, reward, bool(done or truncated), info
    if isinstance(step_out, tuple) and len(step_out) == 4:
        return step_out
    raise ValueError("step 返回格式不符合预期")


def run_cost_benefit_eval(
    episodes: int,
    max_steps: int,
    seed: int,
    graphml_path: str,
    out_path: str,
) -> List[Dict]:
    """
    运行性价比优先策略并输出 eval_metrics.jsonl。
    """
    env = LogisticsEnv(max_steps=max_steps, seed=seed, graphml_path=graphml_path)
    records: List[Dict] = []

    with open(out_path, "w", encoding="utf-8") as f:
        for ep in range(episodes):
            _ = _unwrap_reset(env.reset(seed=seed + ep))
            done = False
            steps = 0
            episode_reward = 0.0
            info = {}

            while not done and steps < max_steps:
                action = env.select_cost_benefit_action()
                step_out = env.step(action)
                _, reward, done, info = _unwrap_step(step_out)
                episode_reward += float(reward)
                steps += 1

            total_distance = 0.0
            avg_soc = 0.0
            served_rate = 0.0
            expired_cnt = 0.0
            try:
                total_distance = sum(v.total_distance_traveled for v in env.vehicles)
                if env.vehicles:
                    avg_soc = sum(v.battery / max(v.max_battery, 1e-6) for v in env.vehicles) / len(env.vehicles)
                expired_cnt = len(getattr(env, "expired_tasks", []))
                total_tasks = (
                    len(getattr(env, "completed_tasks", []))
                    + len(getattr(env, "active_tasks", []))
                    + len(getattr(env, "pending_tasks", []))
                    + expired_cnt
                )
                if total_tasks > 0:
                    served_rate = len(getattr(env, "completed_tasks", [])) / total_tasks
            except Exception:
                total_distance = 0.0
                avg_soc = 0.0
                served_rate = 0.0
                expired_cnt = 0.0

            record = {
                "episode": ep,
                "reward": episode_reward,
                "steps": steps,
                "served_rate": served_rate,
                "avg_soc": avg_soc,
                "expired": expired_cnt,
                "total_distance": total_distance,
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            records.append(record)

    return records


def read_jsonl(path: str) -> List[Dict]:
    """
    读取 jsonl 文件为列表。
    """
    records: List[Dict] = []
    if not os.path.exists(path):
        return records
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except Exception:
                continue
    return records


def limit_records(records: List[Dict], limit: int) -> List[Dict]:
    """
    截取前 N 条记录用于对比。
    """
    if limit <= 0:
        return records
    return records[:limit]


def build_summary(records: List[Dict]) -> Dict:
    """
    计算均值/标准差汇总。
    """
    def _series(key):
        return [r.get(key) for r in records if r.get(key) is not None]

    summary = {"episodes": len(records)}
    for key in ["reward", "served_rate", "expired", "total_distance", "avg_soc"]:
        values = _series(key)
        summary[f"{key}_mean"] = mean(values) if values else 0.0
        summary[f"{key}_std"] = pstdev(values) if len(values) > 1 else 0.0
    return summary


def plot_compare(cb_records: List[Dict], rl_records: List[Dict], out_path: str) -> None:
    """
    生成对比图（reward/完成率/超时/距离）。
    """
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    def _set_cn_font():
        candidates = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "PingFang SC"]
        available = {f.name for f in font_manager.fontManager.ttflist}
        for name in candidates:
            if name in available:
                plt.rcParams["font.sans-serif"] = [name]
                break
        plt.rcParams["axes.unicode_minus"] = False

    _set_cn_font()

    metrics = [
        ("reward", "奖励"),
        ("served_rate", "完成率"),
        ("expired", "超时"),
        ("total_distance", "距离"),
    ]

    fig, axes = plt.subplots(2, 2, figsize=(10, 7))
    axes = axes.flatten()

    for idx, (key, title) in enumerate(metrics):
        ax = axes[idx]
        cb = [r.get(key, 0.0) for r in cb_records]
        rl = [r.get(key, 0.0) for r in rl_records]
        ax.plot(cb, label="性价比优先", color="#2E86DE")
        ax.plot(rl, label="强化学习", color="#E74C3C")
        ax.set_title(title)
        ax.set_xlabel("回合")
        ax.grid(True, alpha=0.3)
        if idx == 0:
            ax.legend()

    plt.tight_layout()
    plt.savefig(out_path, dpi=150)


def main():
    """
    CLI 入口。
    """
    parser = argparse.ArgumentParser(description="同环境对比脚本（广州大学城地图）")
    parser.add_argument("--config", default="utils/config.yaml", help="RL 配置文件")
    parser.add_argument("--checkpoint", default="checkpoints/ppo_episode_10.pt", help="RL 模型权重")
    parser.add_argument("--graphml", default="university_city_map.graphml", help="OSM graphml 路网")
    parser.add_argument("--episodes", type=int, default=50, help="评估回合数")
    parser.add_argument("--max_steps", type=int, default=200, help="每回合最大步数")
    parser.add_argument("--seed", type=int, default=42, help="随机种子")
    parser.add_argument("--out_dir", default="comparison", help="输出目录")
    parser.add_argument("--rl_metrics", default="eval_metrics.jsonl", help="已有 RL 评估数据（jsonl）")
    parser.add_argument("--rl_limit", type=int, default=50, help="RL 评估数据使用条数")
    parser.add_argument("--run_rl_eval", action="store_true", help="强制运行 RL 评估（覆盖现有数据）")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rl_cfg = load_rl_config(args.config)
    rl_cfg["max_episodes"] = args.episodes
    rl_cfg["max_steps"] = args.max_steps
    rl_cfg["graphml_path"] = args.graphml
    rl_cfg["use_graphml"] = True

    cb_eval_path = str(out_dir / "eval_metrics_cost_benefit.jsonl")
    rl_eval_path = str(out_dir / "eval_metrics_rl.jsonl")
    rl_metrics_src = args.rl_metrics

    apply_ev_config_from_rl(rl_cfg, args.graphml, args.max_steps)

    log_msg("INFO", "run_cost_benefit_start", episodes=args.episodes, max_steps=args.max_steps)
    cb_records = run_cost_benefit_eval(
        episodes=args.episodes,
        max_steps=args.max_steps,
        seed=args.seed,
        graphml_path=args.graphml,
        out_path=cb_eval_path,
    )

    if args.run_rl_eval:
        log_msg("INFO", "run_rl_eval_start", episodes=args.episodes, max_steps=args.max_steps)
        rl_cfg["eval_metrics_path"] = rl_eval_path
        if os.path.exists(rl_eval_path):
            os.remove(rl_eval_path)
        try:
            from nev_fleet_rl import evaluate as rl_eval
        except Exception as exc:
            raise RuntimeError("RL 评估模块导入失败（可能与 Python 版本不兼容）") from exc
        rl_eval.evaluate(rl_cfg, args.checkpoint)
        rl_metrics_src = rl_eval_path

    rl_records = read_jsonl(rl_metrics_src)
    rl_records = limit_records(rl_records, args.rl_limit)

    summary = {
        "cost_benefit": build_summary(cb_records),
        "rl": build_summary(rl_records),
        "episodes": args.episodes,
        "max_steps": args.max_steps,
        "graphml": args.graphml,
        "rl_metrics_source": rl_metrics_src,
        "rl_limit": args.rl_limit,
    }
    summary_path = out_dir / "summary_same_env.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    plot_path = str(out_dir / "compare_plots.png")
    plot_compare(cb_records, rl_records, plot_path)

    log_msg("INFO", "compare_done", summary=str(summary_path), plot=plot_path)


if __name__ == "__main__":
    main()
