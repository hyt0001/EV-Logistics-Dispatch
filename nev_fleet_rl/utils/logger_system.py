"""
日志与错误处理工具（MVP 版本）。

设计目标
--------
1) 统一替代 print()，将信息写入 `logs/system.log` 与 `logs/metrics.json`。
2) 提供最小可用的 `log_msg()` / `log_json()` / `ensure()` / `log_exception()` 接口。
3) 不依赖第三方库，保证在精简环境下也可运行。
"""

from __future__ import annotations

import json
import os
import traceback
from datetime import datetime
from typing import Any, Mapping, Optional


_LOG_DIR = "logs"
_SYSTEM_LOG_PATH = os.path.join(_LOG_DIR, "system.log")
_METRICS_PATH = os.path.join(_LOG_DIR, "metrics.json")


def _ensure_log_dir() -> None:
    os.makedirs(_LOG_DIR, exist_ok=True)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def log_msg(level: str, msg: str, **kwargs: Any) -> None:
    """
    记录一条文本日志。

    参数
    ----
    level:
        日志级别，例如 "INFO" / "WARNING" / "ERROR"。
    msg:
        日志正文。
    kwargs:
        额外结构化字段（会被序列化成 JSON）。
    """
    _ensure_log_dir()
    record = {
        "ts": _now_iso(),
        "level": str(level).upper(),
        "msg": str(msg),
        "fields": kwargs or None,
    }
    with open(_SYSTEM_LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def log_json(event: str, payload: Mapping[str, Any], *, level: str = "INFO") -> None:
    """
    记录一条结构化指标日志（JSON 行）。

    说明
    ----
    文件名虽然是 metrics.json，但采用 JSON Lines 形式（每行一个 JSON 对象），
    避免频繁读写全量数组，满足 MVP 快速迭代。
    """
    _ensure_log_dir()
    record = {
        "ts": _now_iso(),
        "level": str(level).upper(),
        "event": str(event),
        "payload": dict(payload),
    }
    with open(_METRICS_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def ensure(condition: bool, msg: str, **kwargs: Any) -> None:
    """
    运行时关键检查。

    条件不满足时会记录 ERROR 并抛出 ValueError。
    """
    if condition:
        return
    log_msg("ERROR", msg, **kwargs)
    raise ValueError(msg)


def log_exception(msg: str, exc: BaseException, *, level: str = "ERROR") -> None:
    """
    记录异常（含堆栈）。
    """
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    log_msg(level, msg, exception=str(exc), traceback=tb)


def read_last_system_logs(max_lines: int = 50) -> list[str]:
    """
    读取最近的若干行 system.log（用于调试/测试）。
    """
    if max_lines <= 0:
        return []
    if not os.path.exists(_SYSTEM_LOG_PATH):
        return []
    with open(_SYSTEM_LOG_PATH, "r", encoding="utf-8") as f:
        lines = f.readlines()
    return [line.rstrip("\n") for line in lines[-max_lines:]]

