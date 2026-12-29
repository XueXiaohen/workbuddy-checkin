#!/usr/bin/env python3
"""WorkBuddy 成长计划 · 盲盒自动开启（服务端直连 API 版）。

与 wb_auto_open_box.py 的区别：
  - 不走本机 wbipc 命名管道，改为直接 HTTPS 调用公网 API；
  - 从环境变量读取账号凭据，因此可在无客户端的服务器上运行；
  - 保持原有安全约束：单次开盒、不重试、输出不含任何凭据。

环境变量（由服务端 Secrets 注入，本脚本不获取、不落盘、不打印凭据）：
  GAOREN_ACCESS_TOKEN  必填，Bearer 凭据（WB_ACCESS_TOKEN 为兼容别名）
  GAOREN_AUTH_DOMAIN   可选，API 域名，默认 www.codebuddy.cn
                       （WB_API_BASE 为兼容别名；实测 www.codebuddy.cn 与
                        www.workbuddy.cn 解析到同一组 IP、同一后端网关）
  WB_ENERGY_PATH       可选，能量接口路径，默认 /activity/growth/energy
  WB_OPEN_PATH         可选，开盒接口路径，默认 /v2/activity/growth/buddy/open

用法：
  python wb_auto_open_box_server.py --json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

DEFAULT_DOMAIN = "www.codebuddy.cn"
ENERGY_PATH = "/activity/growth/energy"
OPEN_PATH = "/v2/activity/growth/buddy/open"
THRESHOLD = 10


def _base() -> str:
    v = (os.environ.get("GAOREN_AUTH_DOMAIN")
         or os.environ.get("WB_API_BASE")
         or DEFAULT_DOMAIN).strip().rstrip("/")
    if v.startswith("http://") or v.startswith("https://"):
        v = v.split("://", 1)[1].split("/", 1)[0]
    return v


def _token() -> str:
    v = (os.environ.get("GAOREN_ACCESS_TOKEN")
         or os.environ.get("WB_ACCESS_TOKEN") or "").strip()
    if not v:
        raise RuntimeError("未设置 GAOREN_ACCESS_TOKEN（Bearer 凭据），请在服务端 Secrets 中配置")
    return v


def call(method: str, path: str, body=None):
    url = "https://" + _base() + path
    headers = {
        "Authorization": "Bearer " + _token(),
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            status = resp.status
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        status = e.code
        raw = e.read().decode("utf-8", "replace")
    try:
        payload = json.loads(raw) if raw else {}
    except ValueError:
        payload = {"_unparsed": True}
    return status, payload


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    result = {"ok": False, "action": "skipped", "channel": "server_api",
              "threshold": THRESHOLD, "opened": False, "api_domain": _base()}
    try:
        _token()
    except RuntimeError as exc:
        result["error"] = str(exc)
        print(json.dumps(result, ensure_ascii=False))
        return 2

    energy_path = os.environ.get("WB_ENERGY_PATH", ENERGY_PATH).strip() or ENERGY_PATH
    open_path = os.environ.get("WB_OPEN_PATH", OPEN_PATH).strip() or OPEN_PATH

    try:
        status, data = call("GET", energy_path)
        payload = data.get("data") if isinstance(data, dict) else None
        if status != 200 or not isinstance(payload, dict):
            result["error"] = "读取能量失败：%s" % json.dumps(
                {"status": status, "code": data.get("code"), "msg": data.get("msg")},
                ensure_ascii=False)
            print(json.dumps(result, ensure_ascii=False))
            return 1
        balance = payload.get("balance")
        result["energy_before"] = balance
        if not isinstance(balance, (int, float)):
            result["error"] = "能量字段缺失或非数值"
            print(json.dumps(result, ensure_ascii=False))
            return 1
        if balance < THRESHOLD:
            result["ok"] = True
            result["reason"] = "energy_below_threshold"
            print(json.dumps(result, ensure_ascii=False))
            return 0

        # 能量达标 → 调用一次开盒接口（单次，不重试）
        status, data = call("POST", open_path, {})
        result["open_status"] = status
        result["open_code"] = data.get("code") if isinstance(data, dict) else None
        result["open_msg"] = data.get("msg") if isinstance(data, dict) else None
        if status != 200 or (isinstance(data, dict) and data.get("code") not in (0, None)):
            result["error"] = "开盒接口返回异常"
            result["open_response"] = data if isinstance(data, dict) else {"_type": str(type(data))}
            print(json.dumps(result, ensure_ascii=False))
            return 1

        result["ok"] = True
        result["action"] = "opened"
        result["opened"] = True
        result["open_response"] = data.get("data") if isinstance(data, dict) else None
        after, _ = call("GET", energy_path)
        after_payload = after.get("data") if isinstance(after, dict) else None
        result["energy_after"] = after_payload.get("balance") if isinstance(after_payload, dict) else None
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as exc:  # noqa: BLE001
        result["error"] = "请求异常：%s" % exc
        print(json.dumps(result, ensure_ascii=False))
        return 3


if __name__ == "__main__":
    sys.exit(main())
