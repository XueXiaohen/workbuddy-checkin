#!/usr/bin/env python3
"""把本机 WorkBuddy accessToken 写入指定 GitHub 仓库的 Actions Secret。

重要说明：
  - 这是一个“对外发送凭据”的可选辅助脚本，只有显式加 --yes 才会执行；
  - 依赖本机已安装并登录 GitHub CLI（gh），且 WorkBuddy 客户端已登录；
  - 令牌只经 stdin 传给 `gh secret set`，不打印、不写入任何文件；
  - 如不愿使用本脚本，可在 GitHub 仓库网页手动创建 Secret。

用法：
  python tools/set_github_secret.py --repo OWNER/REPO --yes
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
VENDOR = BASE / "vendor" / "gaoren-checkin"
sys.path.insert(0, str(VENDOR))


def _redact(text: str, secret: str) -> str:
    if secret:
        text = text.replace(secret, "***")
    return text


def _valid_token(tok: str) -> bool:
    # 与签到脚本通道 C 的格式判断一致：Bearer JWT 为三段式
    return bool(tok) and tok.count(".") == 2 and len(tok) > 20


def load_token():
    """只在本机内存中读取 accessToken，不打印、不落盘。"""
    # 新版桌面端渲染进程名为 WorkBuddy-app.exe，补充到技能默认进程名中
    os.environ.setdefault(
        "GAOREN_CLIENT_PROCS",
        "WorkBuddy-app.exe,WorkBuddy.exe,WorkBuddyAI.exe,CodeBuddy.exe",
    )
    errors = []
    try:
        import wb_credentials  # type: ignore

        try:
            tok, domain, _src = wb_credentials._from_login_state()
            if _valid_token(tok):
                return tok, domain or "www.codebuddy.cn", "本机 WorkBuddy 登录态"
            errors.append("登录态未返回有效令牌")
        except Exception as exc:  # noqa: BLE001
            errors.append("读取本机登录态失败（%s）" % type(exc).__name__)
    except Exception as exc:  # noqa: BLE001
        errors.append("无法加载凭据模块（%s）" % type(exc).__name__)

    env_tok = (os.environ.get("GAOREN_ACCESS_TOKEN") or "").strip()
    if _valid_token(env_tok):
        return env_tok, (os.environ.get("GAOREN_AUTH_DOMAIN") or "www.codebuddy.cn").strip(), "环境变量"

    token_file = Path.home() / ".workbuddy" / "gaoren-checkin" / "token.txt"
    if token_file.is_file():
        try:
            file_tok = token_file.read_text(encoding="utf-8").strip()
            if _valid_token(file_tok):
                domain = "www.codebuddy.cn"
                domain_file = token_file.with_name("domain.txt")
                if domain_file.is_file():
                    domain = domain_file.read_text(encoding="utf-8").strip() or domain
                return file_tok, domain, "本机令牌文件"
        except OSError:
            errors.append("读取令牌文件失败")

    return None, None, "；".join(errors) or "未找到可用令牌"


def _gh(args: list[str], secret: str | None = None, input_text: str | None = None):
    return subprocess.run(
        ["gh"] + args,
        input=input_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="把 WorkBuddy accessToken 写入 GitHub Actions Secret")
    ap.add_argument("--repo", required=True, help="GitHub 仓库，格式 OWNER/REPO")
    ap.add_argument("--domain", default="", help="可选：覆盖 GAOREN_AUTH_DOMAIN")
    ap.add_argument("--yes", action="store_true", help="确认把凭据发送到该 GitHub 仓库的 Secrets")
    args = ap.parse_args()

    if not args.yes:
        print("未执行：本脚本会把本机 WorkBuddy accessToken 发送到 GitHub 仓库的 Actions Secret。")
        print("如确认目标仓库无误，请追加 --yes 后重试；不放心可在 GitHub 网页手动设置。")
        return 2

    if not shutil.which("gh"):
        print("未找到 GitHub CLI（gh）。请先安装并执行 gh auth login，或改在 GitHub 网页手动设置 Secret。")
        return 2

    auth = _gh(["auth", "status"])
    if auth.returncode != 0:
        print("GitHub CLI 尚未登录或登录无效，请先执行 gh auth login。")
        return 2

    token, domain, source = load_token()
    if not token:
        print("未能获取可用 accessToken：%s" % source)
        print("请确认 WorkBuddy 客户端已登录并保持运行，或在 GitHub 网页手动设置 Secret。")
        return 1

    res = _gh(["secret", "set", "GAOREN_ACCESS_TOKEN", "--repo", args.repo, "--app", "actions"],
              input_text=token)
    if res.returncode != 0:
        msg = _redact((res.stderr or res.stdout or "").strip(), token)[:500]
        print("写入 GAOREN_ACCESS_TOKEN 失败（退出码 %s）：%s" % (res.returncode, msg))
        return 1
    print("已写入 GAOREN_ACCESS_TOKEN 到 %s 的 Actions Secrets（值已隐藏）。" % args.repo)

    target_domain = (args.domain or domain or "").strip()
    if target_domain and target_domain != "www.codebuddy.cn":
        res2 = _gh(["secret", "set", "GAOREN_AUTH_DOMAIN", "--repo", args.repo, "--app", "actions"],
                   input_text=target_domain)
        if res2.returncode != 0:
            msg2 = _redact((res2.stderr or res2.stdout or "").strip(), token)[:300]
            print("写入 GAOREN_AUTH_DOMAIN 失败（退出码 %s）：%s" % (res2.returncode, msg2))
            return 1
        print("已写入 GAOREN_AUTH_DOMAIN 到 %s 的 Actions Secrets。" % args.repo)

    print("凭据来源：%s。接下来请在 GitHub Actions 页面手动运行一次工作流验证。" % source)
    return 0


if __name__ == "__main__":
    sys.exit(main())
