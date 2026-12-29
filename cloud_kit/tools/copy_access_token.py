#!/usr/bin/env python3
"""把本机 WorkBuddy accessToken 复制到系统剪贴板，不打印令牌。

用途：在 GitHub 网页手动添加 Actions Secret 时，直接粘贴到 Secret 输入框。

安全提示：
  - 令牌不会显示在终端，也不会写入文件；
  - 但剪贴板可能被 Windows 剪贴板历史或第三方剪贴板工具记录；
  - 粘贴完成后建议运行 `python tools/copy_access_token.py --clear`，
    如开启了剪贴板历史，请在系统设置中清除记录。

用法：
  python tools/copy_access_token.py
  python tools/copy_access_token.py --clear
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from set_github_secret import load_token  # noqa: E402


def copy_text(text: str) -> bool:
    try:
        if sys.platform == "win32":
            proc = subprocess.run(["clip"], input=text, text=True, check=False)
        elif sys.platform == "darwin":
            proc = subprocess.run(["pbcopy"], input=text, text=True, check=False)
        else:
            proc = subprocess.run(["wl-copy"], input=text, text=True, check=False)
        return proc.returncode == 0
    except OSError:
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="复制 WorkBuddy accessToken 到剪贴板（不显示）")
    ap.add_argument("--clear", action="store_true", help="清空剪贴板")
    args = ap.parse_args()

    if args.clear:
        if copy_text(""):
            print("已尝试清空剪贴板。如开启过剪贴板历史，请到系统设置中一并清除。")
            return 0
        print("清空剪贴板失败，请手动复制一段普通文字覆盖。")
        return 1

    token, _domain, source = load_token()
    if not token:
        print("未能获取可用 accessToken：%s" % source)
        print("请确认 WorkBuddy 客户端已登录并保持运行后重试。")
        return 1
    if not copy_text(token):
        print("复制到剪贴板失败；可在 GitHub 网页手动设置，或使用 tools/set_github_secret.py。")
        return 1
    print("已把 accessToken 复制到剪贴板（内容不显示）。")
    print("请到 GitHub Secret 的 Secret 输入框按 Ctrl+V 粘贴，然后点 Add secret。")
    print("完成后建议执行：python tools/copy_access_token.py --clear")
    return 0


if __name__ == "__main__":
    sys.exit(main())
