# 本地服务定时运行（取代 GitHub Actions）设计

日期：2026-11-29
状态：已批准

## 意图与原因

项目原本靠 GitHub Actions 每天定时跑 `checkin.py`，账号与推送密钥放在仓库 Secret 里。用户希望**不再依赖 GitHub**：签到在本机完成，不再需要 Fork 仓库、不再需要配置 Secret，也不受 GitHub schedule 停用策略影响。

## 目标

- 每天 09:18（北京时间）在本机自动运行**一次**签到。
- 账号、推送密钥放在本地 `config.json`，不进 git。
- 电脑睡眠/关机错过的时间点，开机后自动补跑；**当天已签到就跳过**（避免补跑时重复推送）。
- 一键安装 / 一键卸载计划任务；安装脚本**不**替用户签到。

## 非目标

- 不做常驻后台服务进程（不引入循环、不用 `pythonw` 守护）。
- 不做跨平台（只管 Windows；macOS/Linux 用户仍可用 cron 调 `run.bat` 等价命令，但不提供脚本）。
- 不改签到、解析、日志、推送行为。
- 不保留 GitHub Actions 作为可选路径。

## 反目标

- 为了"服务化"把 `checkin.py` 拆成 Flask/FastAPI 之类常驻进程 —— 一次几秒的任务不值得。
- 把 Cookie 写进 `.bat` 或注册表。
- 让缺失配置时静默成功。

## 约束

- Windows 计划任务，任务名 `GLaDOS-Checkin`。
- `config.json` 环境变量优先、文件兜底；键名与现有环境变量一一对应。
- 配置密钥文件必须 ACL 收紧到当前用户，并加入 `.gitignore`。
- **先删后建**：`setup_task.ps1` 与 `remove_task.ps1` 都先 `Unregister-ScheduledTask` 再操作，两条脚本对同一任务都可重复执行。
- 计划任务一律在**后台**运行（`Hidden` + `-WindowStyle Hidden`），不弹窗。
- 时间换算规则：目标时刻固定为 `UTC+8` 的 09:18；若本机时区就是 UTC+8，直接用 09:18；否则按**今天**的 UTC 偏移换算成本机时刻并逐日生效，跨夏令时的那一天可能差一小时（可接受，已记录）。

## 契约

### `checkin.py` 对外约定

- `main(argv=None) -> int`：**不再调用 `sys.exit`**，返回退出码；`if __name__ == "__main__": sys.exit(main())`。`argv` 支持 `--if-not-checked [ACC_ID]`。
- `Config(env=None, config_path=None)`；`config_path` 的默认值由模块级 `CONFIG_FILE` 决定。
- `Config.load_source`：**键的来源按"有任何一个值来自文件"判 `"file"`，否则有任何一个来自环境变量判 `"env"`，都没有为 `"none"`**。只作摘要，不逐键记录。
- `load_error`：**所有错误按顺序拼接**（文件错误在前，账号错误在后），互不覆盖。

### `config.json`

- 键名与四个会话/推送环境变量、`GLADOS_EXCHANGE_PLAN`、`GLADOS_VERBOSE` 完全一致；未知键报错。
- `GLADOS_COOKIES` 可以写 JSON 数组，也可以写字符串（字符串按**旧版 `&` 格式**交给 `Accounts.parse`，不二次 JSON 解析）。
- 值允许 `null`，等价于"未设置"。
- 文件按 `utf-8-sig` 读取，容忍 BOM；顶层不是对象时报错。

## 方案对比

| 方案 | 做法 | 取舍 |
|---|---|---|
| **A. 计划任务 + `.bat`（已选）** | `Register-ScheduledTask` 每天 09:18 调 `run.bat`，`run.bat` 切目录、设 UTF-8、调 `.venv` 解释器、日志落盘 | 零额外依赖；用户在系统"任务计划程序"里可见可改；睡眠时期靠 `StartWhenAvailable` 补跑 |
| B. Python 常驻循环 | 新增 `scheduler.py`，`while True: sleep(...)` 后调 `main()` | 需自己处理开机自启、崩溃重启、时钟漂移；睡眠恢复后的补偿逻辑要自己写 |
| C. 第三方工具 / WSL cron | 依赖额外安装 | 增加用户需要维护的东西，收益为零 |

选择 A：`.venv` 已经存在，配置和排错都集中在一个 `.bat`，出错时能双击看窗口。

## 设计

### 1. 配置来源

`Config` 增加可选参数 `config_path`，默认 `config.json`（相对当前工作目录）。

- 环境变量非空 → 用它。
- 环境变量为空或未设置 → 读 `config.json` 同名键。
- 两者都没有 → 保持现有行为（告警 + `load_error`）。
- `config.json` 出现未知键、非法 JSON → 计入 `load_error`，不抛异常。
- 文件用 `utf-8-sig` 打开，容忍 BOM。
- `GLADOS_COOKIES` 在 JSON 里既可以是数组，也可以是字符串。
- 错误不覆盖：文件层错误与账号层错误按顺序拼接进 `load_error`。
- 环境变量与文件同名键同时存在时环境变量优先；`setup_task.ps1` 发现机器上存在同名环境变量会提示用户，避免读到旧值。

### 2. 启动器 `run.bat`

- `chcp 65001` + `PYTHONUTF8=1`，避免 GBK 控制台吞 emoji。
- `cd /d "%~dp0"`，与计划任务的"起始于"无关；`checkin.py` 的 `config.json` 也按此工作目录查找。
- 用 `.venv\Scripts\python.exe`，找不到时给出安装命令。
- 日志按天追加到 `logs\checkin-<YYYY-MM-DD>.log`（日期由 Python 侧给出，避开中文 `%DATE%` 格式），同时回显到控制台，退出码透传。

### 3. 安装脚本 `scripts/setup_task.ps1`

1. `config.json` 不存在时从示例复制并提示填写后退出。
2. ACL：用 `System.Security.AccessControl` 只保留当前用户与 `SYSTEM`、`Administrators` 的读写（不用 `icacls` 拼字符串，避免域账号/中文用户名出错）。
3. 按「契约」里的时区规则算出本机触发时刻。
4. `Unregister-ScheduledTask`（忽略不存在）→ `New-ScheduledTaskAction`（`run.bat`，`WorkingDirectory` 为项目根）→ `New-ScheduledTaskSettingsSet -StartWhenAvailable -Hidden` → `Register-ScheduledTask`。
5. 不再试跑；改为打印 `Get-ScheduledTaskInfo` 与一句"明天 09:18 首次运行，现在想验证请执行 `run.bat`"。

### 4. 卸载脚本 `scripts/remove_task.ps1`

`Unregister-ScheduledTask -Confirm:$false`。任务不存在时提示"未安装"；其他异常（权限不足等）原样抛出错误信息，不谎称"未安装"。

### 5. 文档

README 删掉 Actions 徽章与 Secret 章节，改为本地部署说明（安装、改时间、看日志、卸载、排错）。文件结构补 `config.example.json` / `run.bat` / `scripts/` / `tests/`。

## 交给实现者的部分

- 日志文件是否需要轮转（`logs/` 已在 `.gitignore`，暂不轮转）。
- `config.json` 的 ACL 写法细节（`FileSecurity` API 的具体调用）。
- README 章节顺序：沿用现有「快速开始 → 配置 → 消息推送 → 本地定时运行 → 问题排查 → FAQ → 文件结构 → 更新日志」。

## 已裁定的问题（评审后补充）

| 问题 | 裁定 |
|---|---|
| 09:18 还是保留 12:18 两次？ | 只跑一次 09:18，用户已确认 |
| 补跑会不会重复签到？ | `--if-not-checked` 先查状态，今天签过就跳过并返回 0 |
| `load_source` 语义 | 摘要值（见「契约」），不逐键记录 |
| 多个配置错误如何呈现 | 全部拼接进 `load_error`，先文件层后账号层 |
| `GLADOS_COOKIES` 字符串形式 | 按旧版 `&` 格式解析 |
| 安装脚本要不要试跑 | 不要，避免替用户真实签到 |
| 开机补跑 | `StartWhenAvailable` 开启 |
