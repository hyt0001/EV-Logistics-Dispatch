import json
import re
from pathlib import Path
from statistics import mean, pstdev

ROOT = Path(".")
RUN_LOGS = ROOT / "run_logs"
OUT_DIR = ROOT / "comparison"

# ASCII-only, decode at runtime
LOG_GLOB_ESC = "\\u6027\\u4ef7\\u6bd4\\u4f18\\u5148*.txt"
LABEL_SCORE_ESC = "\\u6700\\u7ec8\\u5f97\\u5206"
LABEL_COMPLETION_ESC = "\\u4efb\\u52a1\\u5b8c\\u6210\\u7387"
LABEL_EXPIRED_ESC = "\\u4efb\\u52a1\\u8d85\\u65f6\\u6570"
LABEL_AVG_TIME_ESC = "\\u5e73\\u5747\\u5b8c\\u6210\\u65f6\\u95f4"
LABEL_TOTAL_DIST_ESC = "\\u603b\\u884c\\u9a76\\u8ddd\\u79bb"
LABEL_MAP_ESC = "\\u5730\\u56fe\\u5c3a\\u5bf8"
LABEL_NODES_ESC = "\\u8282\\u70b9\\u6570\\u91cf"
LABEL_VEHICLES_ESC = "\\u8f66\\u8f86\\u6570\\u91cf"
LABEL_STATIONS_ESC = "\\u5145\\u7535\\u7ad9\\u6570\\u91cf"
LABEL_SPEED_ESC = "\\u8f66\\u8f86\\u901f\\u5ea6"
LABEL_BATTERY_ESC = "\\u7535\\u6c60\\u5bb9\\u91cf"
LABEL_ENERGY_ESC = "\\u80fd\\u8017\\u7387"
LABEL_TASK_PROB_ESC = "\\u4efb\\u52a1\\u751f\\u6210\\u6982\\u7387"
LABEL_SIM_TIME_ESC = "\\u4eff\\u771f\\u65f6\\u957f"

FLOAT_RE = r"(-?\d+(?:\.\d+)?)"
INT_RE = r"(-?\d+)"


def _u(s: str) -> str:
    return s.encode("utf-8").decode("unicode_escape")


def _search_float(text: str):
    m = re.search(FLOAT_RE, text)
    if not m:
        return None
    try:
        return float(m.group(1))
    except Exception:
        return None


def _search_int(text: str):
    m = re.search(INT_RE, text)
    if not m:
        return None
    try:
        return int(m.group(1))
    except Exception:
        return None


def _has_label(line: str, label: str) -> bool:
    return label in line


def _normalize_line(line: str) -> str:
    return line.strip().lstrip("\ufeff")


def parse_cost_benefit_logs():
    summaries = []
    pattern = _u(LOG_GLOB_ESC)
    files = sorted(RUN_LOGS.glob(pattern))
    for fp in files:
        text = fp.read_text(encoding="utf-8", errors="replace")
        s = {"file": str(fp)}

        for line in text.splitlines():
            line = _normalize_line(line)
            if not line:
                continue

            if _has_label(line, _u(LABEL_SCORE_ESC)):
                val = _search_float(line)
                if val is not None:
                    s["total_score"] = val

            if _has_label(line, _u(LABEL_COMPLETION_ESC)):
                m = re.search(r"(\d+)\s*/\s*(\d+).*?(\d+(?:\.\d+)?)\s*%", line)
                if m:
                    s["tasks_completed"] = int(m.group(1))
                    s["tasks_total"] = int(m.group(2))
                    try:
                        s["completion_pct"] = float(m.group(3))
                    except Exception:
                        s["completion_pct"] = None

            if _has_label(line, _u(LABEL_EXPIRED_ESC)):
                val = _search_int(line)
                if val is not None:
                    s["tasks_expired"] = val

            if _has_label(line, _u(LABEL_AVG_TIME_ESC)):
                val = _search_float(line)
                if val is not None:
                    s["avg_completion_time"] = val

            if _has_label(line, _u(LABEL_TOTAL_DIST_ESC)):
                val = _search_float(line)
                if val is not None:
                    s["total_distance"] = val

            if _has_label(line, _u(LABEL_MAP_ESC)):
                nums = re.findall(INT_RE, line)
                if len(nums) >= 2:
                    s["map_width"] = int(nums[0])
                    s["map_height"] = int(nums[1])

            if _has_label(line, _u(LABEL_NODES_ESC)):
                s["nodes"] = _search_int(line)
            if _has_label(line, _u(LABEL_VEHICLES_ESC)):
                s["vehicles"] = _search_int(line)
            if _has_label(line, _u(LABEL_STATIONS_ESC)):
                s["stations"] = _search_int(line)
            if _has_label(line, _u(LABEL_SPEED_ESC)):
                s["speed"] = _search_float(line)
            if _has_label(line, _u(LABEL_BATTERY_ESC)):
                s["battery_capacity"] = _search_float(line)
            if _has_label(line, _u(LABEL_ENERGY_ESC)):
                s["energy_consumption"] = _search_float(line)
            if _has_label(line, _u(LABEL_TASK_PROB_ESC)):
                s["task_generation_prob"] = _search_float(line)
            if _has_label(line, _u(LABEL_SIM_TIME_ESC)):
                s["sim_time"] = _search_int(line)

        summaries.append(s)
    return summaries


def parse_rl_eval():
    metrics_path = ROOT / "eval_metrics.jsonl"
    records = []
    if metrics_path.exists():
        for line in metrics_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except Exception:
                continue

    summary = {"source": str(metrics_path), "episodes": len(records)}
    if records:
        rewards = [r.get("reward", 0.0) for r in records]
        served = [r.get("served_rate") for r in records if r.get("served_rate") is not None]
        avg_soc = [r.get("avg_soc") for r in records if r.get("avg_soc") is not None]
        expired = [r.get("expired") for r in records if r.get("expired") is not None]

        summary.update(
            {
                "reward_mean": mean(rewards) if rewards else 0.0,
                "reward_std": pstdev(rewards) if len(rewards) > 1 else 0.0,
                "served_rate_mean": mean(served) if served else 0.0,
                "avg_soc_mean": mean(avg_soc) if avg_soc else 0.0,
                "expired_mean": mean(expired) if expired else 0.0,
            }
        )
    return summary


def write_outputs(rl_summary, cb_summaries):
    OUT_DIR.mkdir(exist_ok=True)
    summary = {"rl_eval": rl_summary, "cost_benefit_logs": cb_summaries}
    (OUT_DIR / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines = []
    lines.append("# 策略对比报告")
    lines.append("")
    lines.append("## 强化学习评估汇总")
    lines.append(f"- 数据源: {rl_summary.get('source','N/A')}")
    lines.append(f"- 评估回合: {rl_summary.get('episodes',0)}")
    lines.append(
        f"- 奖励均值/标准差: {rl_summary.get('reward_mean',0):.2f} / {rl_summary.get('reward_std',0):.2f}"
    )
    lines.append(f"- 完成率均值: {rl_summary.get('served_rate_mean',0):.3f}")
    lines.append(f"- 平均SOC: {rl_summary.get('avg_soc_mean',0):.3f}")
    lines.append(f"- 超时单均值: {rl_summary.get('expired_mean',0):.2f}")
    lines.append("")
    lines.append("## 性价比优先策略日志（run_logs）")
    if not cb_summaries:
        lines.append("- 未找到性价比优先日志。")
    else:
        for s in cb_summaries:
            lines.append(f"- 文件: {s.get('file')}")
            lines.append(f"  - 最终得分: {s.get('total_score','N/A')}")
            lines.append(
                f"  - 完成率: {s.get('tasks_completed','?')}/{s.get('tasks_total','?')} ({s.get('completion_pct','?')}%)"
            )
            lines.append(f"  - 超时单: {s.get('tasks_expired','N/A')}")
            lines.append(f"  - 平均完成时间: {s.get('avg_completion_time','N/A')}")
            lines.append(f"  - 总行驶距离: {s.get('total_distance','N/A')}")
            lines.append(
                "  - 配置: "
                f"map={s.get('map_width','?')}x{s.get('map_height','?')}, "
                f"nodes={s.get('nodes','?')}, vehicles={s.get('vehicles','?')}, "
                f"stations={s.get('stations','?')}, task_prob={s.get('task_generation_prob','?')}"
            )

    lines.append("")
    lines.append("## 可比性说明")
    lines.append("- 目前两类日志来源环境不同，指标不可直接横向比较。")
    lines.append("- 建议在同一地图、车辆数、任务生成概率、奖励定义下重复评估后再做结论。")

    (OUT_DIR / "report.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    rl_summary = parse_rl_eval()
    cb_summaries = parse_cost_benefit_logs()
    write_outputs(rl_summary, cb_summaries)
    print("Wrote:", OUT_DIR / "summary.json")
    print("Wrote:", OUT_DIR / "report.md")
