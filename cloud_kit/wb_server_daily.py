#!/usr/bin/env python3
"""WorkBuddy 加油站 · 服务端每日代签统一入口（零本机客户端依赖）。

顺序执行且各仅一次：
  1) wb_auto_checkin.py --channel C --json   （签到 + 连签查看 + 旅行）
  2) wb_auto_open_box_server.py --json       （可选：成长计划盲盒，默认关闭；
                                               设置 WB_OPEN_BOX=1 后能量>=10 才开 1 次）

安全约束：
  - 凭据只从环境变量 GAOREN_ACCESS_TOKEN 读取，绝不打印、不落盘；
  - 强制屏蔽本机登录态读取路径，确保不接触本机凭据；
  - 单实例文件锁，防止并发/重复运行导致重复开盒；
  - 不重试、不循环开盒；不执行 --redeem / --lottery。

用法：GAOREN_ACCESS_TOKEN=... python wb_server_daily.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
LOCK_NAME = "wb_server_daily.lock"
LOCK_MAX_AGE = 15 * 60  # 秒，超过则视为陈旧锁

STATUS_SET = {
    "checkin": ("success", "already_checked", "skipped"),
    "streak": ("ready", "redeemed", "locked", "skipped"),
    "lottery": ("drawn", "no_chance", "skipped"),
    "travel": ("departed", "arrived_claimed", "claimed", "traveling",
               "idle_limit", "skipped"),
}


def _token_present() -> bool:
    return bool((os.environ.get("GAOREN_ACCESS_TOKEN")
                 or os.environ.get("WB_ACCESS_TOKEN") or "").strip())


def _redact(text: str) -> str:
    """在内存中脱敏：即使上游异常输出包含凭据，也不出现在最终输出里。"""
    for key in ("GAOREN_ACCESS_TOKEN", "WB_ACCESS_TOKEN"):
        tok = (os.environ.get(key) or "").strip()
        if tok:
            text = text.replace(tok, "***")
    return text


def _checkin_script() -> Path:
    vendored = BASE / "vendor" / "gaoren-checkin" / "wb_auto_checkin.py"
    if vendored.is_file():
        return vendored
    return Path.home() / ".workbuddy" / "skills" / "gaoren-workbuddy-checkin" / "scripts" / "wb_auto_checkin.py"


def _acquire_lock():
    path = Path(tempfile.gettempdir()) / LOCK_NAME
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.write(fd, str(os.getpid()).encode("ascii"))
        os.close(fd)
        return path, None
    except FileExistsError:
        try:
            age = time.time() - path.stat().st_mtime
            if age > LOCK_MAX_AGE:
                path.unlink(missing_ok=True)
                return _acquire_lock()
        except OSError:
            pass
        return None, "已有运行实例持有锁（%s），本次退出以避免重复开盒" % path.name
    except OSError as exc:
        return None, "无法创建运行锁：%s" % type(exc).__name__


def _run(script: Path, args: list[str], env: dict, timeout: int):
    """运行单个脚本一次，不重试；返回 (退出码, 解析后的 JSON dict)。"""
    try:
        proc = subprocess.run(
            [sys.executable, str(script)] + args,
            env=env, capture_output=True, text=True, timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, {"ok": False, "error": "脚本执行超时（%ss）" % timeout}
    except OSError as exc:
        return 125, {"ok": False, "error": "无法启动脚本：%s" % type(exc).__name__}

    out = _redact((proc.stdout or "").strip())
    err = _redact((proc.stderr or "").strip())
    payload = None
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                payload = json.loads(line)
                break
            except ValueError:
                continue
    if payload is None:
        # 技能 v1.2.2 的 --json 使用 indent=2 多行输出，需按整段解析
        try:
            payload = json.loads(out)
        except ValueError:
            lines = out.splitlines()
            for i, line in enumerate(lines):
                if line.strip().startswith("{"):
                    try:
                        payload = json.loads("\n".join(lines[i:]))
                        break
                    except ValueError:
                        continue
    if payload is None:
        payload = {"ok": False, "error": "未解析到 JSON 输出"}
        if err:
            payload["stderr"] = err[:300]
    return proc.returncode, payload


def main() -> int:
    result = {"ok": False, "channel": "server_api", "checkin": None,
              "open_box": None, "anomalies": []}

    if not _token_present():
        result["error"] = "未设置 GAOREN_ACCESS_TOKEN，请在平台 Secrets 中配置"
        print(json.dumps(result, ensure_ascii=False))
        return 2

    lock_path, lock_err = _acquire_lock()
    if lock_err:
        result["error"] = lock_err
        print(json.dumps(result, ensure_ascii=False))
        return 4

    try:
        env = os.environ.copy()
        # 强制屏蔽本机登录态路径，保证服务端只走通道 C，不接触本机凭据
        env["GAOREN_LOGIN_STATE"] = os.path.join(
            tempfile.gettempdir(), "__wb_server_disabled_login_state__")
        env.pop("GAOREN_CHECKIN_LOG", None)

        checkin_script = _checkin_script()
        open_script = BASE / "wb_auto_open_box_server.py"
        open_enabled = os.environ.get("WB_OPEN_BOX", "0").strip().lower() in (
            "1", "true", "yes", "on")
        if not checkin_script.is_file() or (open_enabled and not open_script.is_file()):
            result["error"] = "缺少脚本文件"
            print(json.dumps(result, ensure_ascii=False))
            return 2

        code1, checkin = _run(checkin_script, ["--channel", "C", "--json"], env, 120)
        checkin["exit_code"] = code1
        result["checkin"] = checkin
        for step in checkin.get("steps") or []:
            name, status = step.get("name"), step.get("status")
            if name in STATUS_SET and status not in STATUS_SET[name]:
                result["anomalies"].append("非法状态：%s=%s" % (name, status))
        for a in checkin.get("anomalies") or []:
            result["anomalies"].append("签到：" + str(a))
        if not checkin.get("ok"):
            result["anomalies"].append("签到失败（退出码 %s）：%s" % (
                code1, checkin.get("error") or "未知原因"))

        # 开盒为可选消费型步骤：默认关闭，仅 WB_OPEN_BOX=1 时执行一次，绝不重试
        if open_enabled:
            code2, open_box = _run(open_script, ["--json"], env, 60)
            open_box["exit_code"] = code2
            result["open_box"] = open_box
            if not open_box.get("ok"):
                result["anomalies"].append("开盒失败（退出码 %s）：%s" % (
                    code2, open_box.get("error") or "未知原因"))
        else:
            result["open_box"] = {"ok": True, "action": "skipped",
                                  "reason": "disabled_by_config", "opened": False}

        result["ok"] = bool(checkin.get("ok") and result["open_box"].get("ok")
                            and not result["anomalies"])
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result["ok"] else 1
    finally:
        try:
            lock_path.unlink(missing_ok=True)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
