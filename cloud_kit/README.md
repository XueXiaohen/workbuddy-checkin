# WorkBuddy 加油站 · 云端每日签到包

## 这个包解决什么

本机脚本依赖 WorkBuddy 桌面客户端本机 RPC，**电脑关机后不可能在本机继续运行**。本包把执行放到始终在线的云端（GitHub Actions 或 Linux 云主机），因此你的电脑可以关机。

云端执行走 HTTPS API，需要把 WorkBuddy 的 accessToken 作为 Secret 注入环境变量 `GAOREN_ACCESS_TOKEN`。脚本不把令牌写入仓库或输出日志。

## 包内文件

| 路径 | 作用 |
|---|---|
| `wb_server_daily.py` | 统一入口：签到 + 连签查看 + 旅行；开盒默认关闭，`WB_OPEN_BOX=1` 时最多开 1 次 |
| `wb_auto_open_box_server.py` | 可选的开盒服务端脚本（能量 ≥10 才调用一次） |
| `vendor/gaoren-checkin/` | 签到技能 v1.2.2 自包含副本（MIT），含 `wb_auto_checkin.py` 及依赖 |
| `.github/workflows/daily-checkin.yml` | GitHub Actions 每天北京时间 10:00 运行，支持手动触发 |
| `tools/copy_access_token.py` | 本机小工具：把 accessToken 复制到剪贴板，不显示、不落盘 |
| `tools/set_github_secret.py` | 可选助手：把本机登录态令牌写入 GitHub Secret，需显式 `--yes` |

## 方案 A：GitHub Actions（推荐，不需要自己的服务器）

前提：GitHub 账号；建议新建**私有仓库**；WorkBuddy 客户端在本机处于已登录状态（用于取得 accessToken）。

### 1. 上传本包到仓库根目录

在 GitHub 新建私有仓库后，把本目录的**全部文件**上传到仓库根目录，保持目录结构不变，尤其是隐藏目录：

```
.github/workflows/daily-checkin.yml
wb_server_daily.py
wb_auto_open_box_server.py
vendor/gaoren-checkin/...
```

### 2. 写入 accessToken Secret

先取得令牌（如果不知道 accessToken 在哪）：在部署包根目录执行

```bash
python tools/copy_access_token.py
```

脚本会把 WorkBuddy 登录态中的令牌复制到本机剪贴板，**不显示、不落盘**。粘贴到 GitHub 后，建议执行 `python tools/copy_access_token.py --clear` 清空剪贴板；如开启过系统剪贴板历史，请到系统设置中一并清除。

方式一（网页手动）：

1. 打开仓库 `Settings` → 左侧 `Secrets and variables` → `Actions`
2. 点击 `New repository secret`
3. `Name` 填 `GAOREN_ACCESS_TOKEN`
4. `Secret` 粘贴上一步复制的令牌（不要加 `Bearer ` 前缀、不要带换行）
5. 点击 `Add secret`
6. 可选：若接口域名不是 `www.codebuddy.cn`，另建 `GAOREN_AUTH_DOMAIN`

**不要把令牌粘贴到对话、Issue、README 或代码中。**

方式二（本机助手，需已安装并登录 GitHub CLI）：

```bash
python tools/set_github_secret.py --repo OWNER/REPO --yes
```

- 不加 `--yes` 只提示、不读取凭据、不发送。
- 加 `--yes` 后在本机读取 WorkBuddy 登录态，通过 stdin 传给 `gh secret set`；不回显令牌、不落盘。
- 若本机助手不可用，改用网页手动设置。

### 3. 手动运行一次验证

1. 仓库 `Actions` 页启用工作流（若被禁用）。
2. 打开 `WorkBuddy 每日签到` → `Run workflow`。
3. 查看运行日志中的 JSON：
   - `ok=true`；
   - `checkin.ok=true` 且 `checkin.steps` 中 `checkin` 为 `success` 或 `already_checked`；
   - 默认 `open_box.action=skipped`、`reason=disabled_by_config`（这是正常的：默认只签到）。
4. 成功后定时计划为每天 UTC 02:00（北京时间 10:00）。

### 4. 是否启用自动开盒

默认流程**只签到，不消费能量开盲盒**。如确认要让云端流程在签到后自动开盒（能量 ≥10 时调用 1 次，不重试），把 `.github/workflows/daily-checkin.yml` 中：

```yaml
WB_OPEN_BOX: "0"
```

改为 `"1"`。当前开盒服务端路径未在本环境用真实令牌实测，启用后请先手动运行一次确认；如失败，日志会给出 HTTP 状态与错误码。

### 5. 避免重复消费

云端跑通后，请停用原电脑上的签到自动化（尤其是带开盒的定时任务），避免同一天两边各开 1 次盲盒。建议先让云端连续成功运行 1 天后再停用本机任务。

## 方案 B：Linux 云主机 / 常开服务器（更稳定）

任何长期在线的 Linux 主机（VPS、云函数容器）均可，不依赖 GitHub：

```bash
# 目录放 /opt/workbuddy-checkin，令牌放权限 600 的环境文件
sudo install -d -m 700 /etc/workbuddy-checkin
sudoedit /etc/workbuddy-checkin/env
# 写入一行：GAOREN_ACCESS_TOKEN=<your token>
sudo chmod 600 /etc/workbuddy-checkin/env

# 定时任务（每天北京时间 10:00；主机时区需为 Asia/Shanghai）
crontab -e
```

crontab 示例（请按实际 Python 路径调整）：

```cron
0 10 * * * . /etc/workbuddy-checkin/env; cd /opt/workbuddy-checkin && /usr/bin/python3 wb_server_daily.py >> /var/log/workbuddy-checkin.log 2>&1
```

不要把令牌直接写在 crontab 命令行或脚本参数里。无需桌面客户端；但令牌过期后需更新环境文件。

## 结果判断与限制

- 退出码 `0` 且输出 `ok=true` 表示成功；`2` 表示缺少令牌或脚本；`1` 表示接口/执行失败；`4` 表示已有实例在运行。
- 云方案不依赖本机开机，但**依赖 accessToken 有效**。若返回 HTTP 401，说明令牌失效：在 WorkBuddy 客户端重新登录刷新后，更新 GitHub Secret / 环境文件。本包不包含自动刷新令牌逻辑。
- GitHub Actions 的定时触发可能因平台负载延迟几分钟；免费额度与定时策略以 GitHub 当前规则为准。
- 只走签到、连签查看、旅行流程；不执行 `--redeem`（连签兑换）和 `--lottery`（抽奖）。
- 令牌只保存在部署平台的 Secret/环境文件；仓库内不含任何真实凭据。若怀疑令牌泄露，请在 WorkBuddy 客户端重新登录使其失效后更新 Secret。
