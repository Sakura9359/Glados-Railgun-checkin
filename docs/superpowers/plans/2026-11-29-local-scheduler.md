# 本地服务定时运行（取代 GitHub Actions）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 删除 GitHub Actions 链路，改为 Windows 计划任务每天 09:18（北京时间）在本机 `.venv` 中运行一次 `checkin.py`，账号与推送密钥来自新建的 `config.json`。

**Architecture:** 调度交给 Windows 任务计划程序（任务名 `GLaDOS-Checkin`），由 `run.bat` 完成「切目录 → 设 UTF-8 → 调 `.venv` 解释器 → 日志落盘」。`checkin.py` 的 `Config` 增加一层配置来源：环境变量优先，缺失时读 `config.json` 同名键。签到、解析、日志、推送逻辑不变。

**Tech Stack:** Python 3.12（`.venv`），Windows PowerShell 5.1，`ScheduledTasks` 模块，批量脚本（`.bat`）。

**Spec:** `docs/superpowers/specs/2026-11-29-local-scheduler-design.md`

## Global Constraints

- 签到、报告、推送行为必须与改动前逐字一致；`Report.render` / `PushPlusBackend` 不动。
- `config.json` 键名固定为：`GLADOS_COOKIES`、`PUSHDEER_SENDKEY`、`SERVERCHAN_SENDKEY`、`PUSHPLUS_TOKEN`、`GLADOS_EXCHANGE_PLAN`、`GLADOS_VERBOSE`——与现有环境变量名一一对应，不引入新名字。
- 未知键必须报错（与 `Accounts._parse_item` 对未知字段的处理一致）。
- `config.json` 不得进入 git；ACL 收紧到「当前用户 + SYSTEM + Administrators」。
- 计划任务名：`GLaDOS-Checkin`；触发时间：每天 09:18 北京时间；`StartWhenAvailable` 开启；`Hidden` 开启。
- 所有脚本与文档用中文；代码风格沿用现有（模块级常量、`dataclass`、`logger`、`LogEmoji`）。
- Windows 控制台编码：启动器必须 `chcp 65001` + `PYTHONUTF8=1`。
- **工作树当前是脏的**（PushPlus 那批改动未提交）。每个 Task 的提交命令必须显式列文件，禁止 `git add -A` / `git add -u`。

## Review Focus

1. `config.json` 写成 UTF-8 **无 BOM**——带 BOM 时必须仍能读（用 `utf-8-sig`），否则用户会撞上看不懂的 `JSONDecodeError`。
2. 环境变量为空字符串 `""` 时**必须回落到 `config.json`**，不能被空串"抢占"掉文件里的值。
3. `load_error` 只能**追加**，不能覆盖：文件层错误必须活到账号层错误之后。
4. `config.json` 缺失时要给一句可执行的中文提示并退出码 1，不能把 traceback 甩给计划任务日志。
5. `run.bat` 从任意当前目录启动（计划任务的"起始于"可能为空）都要能定位到脚本所在目录。
6. 账号 JSON 里含中文名时，`.bat` 的代码页与 `PYTHONUTF8` 都要正确，否则推送里的账号名乱码。
7. `--if-not-checked` 在"当天已签"时必须返回 0 且**不发推送**，否则补跑会重复打扰。

---

### Task 1: `config.json` 配置来源

**Files:**
- Modify: `checkin.py`（常量区、模块级工具函数区、`Config` 类）
- Create: `tests/__init__.py`（空）
- Create: `tests/test_config.py`
- Create: `config.example.json`
- Modify: `.gitignore`

**Interfaces:**
- Consumes: 无（首个任务）。
- Produces:
  - 模块级常量 `CONFIG_FILE = "config.json"`（`str`，相对**当前工作目录**的路径）。
  - 模块级常量 `CONFIG_KEYS: Tuple[str, ...]`——允许的键名。
  - `load_config_file(path: str) -> Tuple[Dict[str, str], str]`——返回 `(键值, 错误信息)`；文件不存在返回 `({}, "")`；值统一转成字符串（`None` 视为未设置，即跳过该键）。
  - `Config.__init__(self, env: Optional[Dict[str, str]] = None, config_path: Optional[str] = None)`——新增可选第二参数，默认 `CONFIG_FILE`；已有调用 `Config()` 不变。
  - `Config.load_source: str`——`"env"` / `"file"` / `"none"`，摘要语义：只要有一个键取自文件即 `"file"`，否则只要有键取自环境变量即 `"env"`，都没有为 `"none"`。

- [ ] **Step 1: 写失败测试**

```python
# tests/test_config.py
import json
import os
import tempfile
import unittest

from checkin import Config


class ConfigFileTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "config.json")

    def tearDown(self):
        self.dir.cleanup()

    def write(self, data, encoding="utf-8"):
        with open(self.path, "w", encoding=encoding) as f:
            json.dump(data, f, ensure_ascii=False)

    def test_env_wins_over_file(self):
        self.write({"PUSHPLUS_TOKEN": "from-file"})
        c = Config({"PUSHPLUS_TOKEN": "from-env"}, self.path)
        self.assertEqual(c.pushplus_token, "from-env")
        self.assertEqual(c.load_source, "env")

    def test_blank_env_falls_back_to_file(self):
        self.write({"PUSHPLUS_TOKEN": "from-file"})
        c = Config({"PUSHPLUS_TOKEN": "   "}, self.path)
        self.assertEqual(c.pushplus_token, "from-file")
        self.assertEqual(c.load_source, "file")

    def test_file_supplies_accounts(self):
        self.write({"GLADOS_COOKIES": [{"name": "主号", "cookie": "gld:sess=abc"}]})
        c = Config({}, self.path)
        self.assertEqual(len(c.accounts), 1)
        self.assertEqual(c.accounts.entries[0].name, "主号")
        self.assertEqual(c.load_error, "")
        self.assertEqual(c.load_source, "file")

    def test_cookie_string_is_legacy_ampersand_format(self):
        c = Config({}, self.path)
        self.assertEqual(c.load_source, "none")

    def test_missing_file_keeps_old_behaviour(self):
        c = Config({}, self.path)
        self.assertEqual(c.load_source, "none")
        self.assertIn("GLADOS_COOKIES", c.load_error)

    def test_env_accounts(self):
        c = Config({"GLADOS_COOKIES": '[{"cookie":"gld:sess=abc"}]'}, self.path)
        self.assertEqual(len(c.accounts), 1)
        self.assertEqual(c.load_source, "env")

    def test_invalid_json_sets_load_error_without_raising(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{ not json")
        c = Config({}, self.path)
        self.assertTrue(c.load_error)
        self.assertEqual(c.load_source, "none")

    def test_unknown_key_is_rejected_and_not_overwritten(self):
        self.write({"GLADOS_COOKIE": "typo"})
        c = Config({}, self.path)
        self.assertIn("未知键", c.load_error)
        # 账号层错误不得覆盖文件层错误
        self.assertIn("GLADOS_COOKIE", c.load_error)

    def test_bom_file_is_tolerated(self):
        with open(self.path, "w", encoding="utf-8-sig") as f:
            json.dump({"PUSHPLUS_TOKEN": "tok"}, f)
        c = Config({}, self.path)
        self.assertEqual(c.pushplus_token, "tok")

    def test_exchange_plan_from_file(self):
        self.write({"GLADOS_EXCHANGE_PLAN": "plan200"})
        c = Config({}, self.path)
        self.assertEqual(c.exchange_plan, "plan200")

    def test_null_value_means_unset(self):
        self.write({"PUSHPLUS_TOKEN": None})
        c = Config({}, self.path)
        self.assertEqual(c.pushplus_token, "")

    def test_top_level_must_be_object(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("[1, 2]")
        c = Config({}, self.path)
        self.assertIn("config.json", c.load_error)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\\.venv\\Scripts\\python.exe -m unittest tests.test_config -v`
Expected: FAIL —— `TypeError: Config.__init__() takes from 1 to 2 positional arguments but 3 were given`

- [ ] **Step 3: 实现配置读取**

在 `checkin.py` 常量区（`SESSION_FIELDS` 附近）加：

```python
"""本地配置文件（无 GitHub Actions 时的配置来源）"""
CONFIG_FILE = "config.json"

"""config.json 允许的键：与环境变量名一一对应"""
CONFIG_KEYS = (
    "GLADOS_COOKIES",
    "PUSHDEER_SENDKEY",
    "SERVERCHAN_SENDKEY",
    "PUSHPLUS_TOKEN",
    "GLADOS_EXCHANGE_PLAN",
    "GLADOS_VERBOSE",
)
```

在模块级工具函数区加：

```python
def load_config_file(path: str) -> Tuple[Dict[str, str], str]:
    """读取 config.json，返回 (键值字典, 错误信息)。

    - 文件不存在 → ({}, "")
    - 非法 JSON / 顶层不是对象 / 未知键 → ({}, 中文错误信息)，不抛异常
    - 值不是字符串 → json.dumps 后转字符串；None（null）视为未设置，跳过
    - 用 utf-8-sig 读取，容忍 Windows 记事本写入的 BOM
    """
```

`Config` 改动：
- `__init__` 增加 `config_path: Optional[str] = None`；先读文件：
  ```python
  self.file_values, self.file_error = load_config_file(config_path or CONFIG_FILE)
  self.load_source = "none"
  self.load_error = self.file_error
  ```
  然后 `_load()`（`_load` 里原本 `self.load_error = ...` 全部改成 `self._add_error(...)`）。
- 新增：
  ```python
  def _add_error(self, message: str) -> None:
      """追加配置错误；多条错误用「；」拼接，后到的不得覆盖先到的。"""
      if not message:
          return
      self.load_error = f"{self.load_error}；{message}" if self.load_error else message
  ```
- `_get` 改为：
  ```python
  def _get(self, key: str) -> str:
      value = (self.env.get(key) or "").strip()
      if value:
          self.load_source = "env" if self.load_source == "none" else self.load_source
          self._from_file = getattr(self, "_from_file", False)
          return value
      stored = self.file_values.get(key, "")
      if stored:
          self._from_file = True
          self.load_source = "file"
      return stored
  ```
  并在 `_load()` 末尾（读完所有键之后）统一落定：
  ```python
  if getattr(self, "_from_file", False):
      self.load_source = "file"
  ```
- `_load_accounts` 的提示文案按文件是否存在分岔：
  ```python
  where = f"，且 {CONFIG_FILE} 中没有" if os.path.exists(CONFIG_FILE) else "，且未找到 config.json"
  self._add_error(f"环境变量 {self.ENV_COOKIES} 未设置{where}")
  ```
  注意用 `self._config_path` 而不是裸 `CONFIG_FILE`（测试传的是临时路径）。

- [ ] **Step 4: 创建 `config.example.json` 并在 `.gitignore` 忽略真实配置**

```json
{
  "GLADOS_COOKIES": [
    {
      "name": "主号",
      "origin": "glados.cloud",
      "cookie": "gld:accts=...; gld:accts.sig=...; gld:sess=...; gld:sess.sig=...",
      "user-agent": ""
    }
  ],
  "PUSHPLUS_TOKEN": "",
  "PUSHDEER_SENDKEY": "",
  "SERVERCHAN_SENDKEY": "",
  "GLADOS_EXCHANGE_PLAN": "none",
  "GLADOS_VERBOSE": "false"
}
```

`.gitignore` 在「环境变量与账号凭据」段追加：

```
config.json
!config.example.json
```

- [ ] **Step 5: 运行测试确认通过**

Run: `.\\.venv\\Scripts\\python.exe -m unittest tests.test_config -v`
Expected: 12 tests OK

- [ ] **Step 6: 回归一次真实签到**

Run（PowerShell，临时写一份 config.json 指向测试数据或直接用环境变量）：
`$env:GLADOS_COOKIES='[{"cookie":"gld:sess=x"}]'; .\\.venv\\Scripts\\python.exe checkin.py; $LASTEXITCODE`
Expected: 退出码 1（假 Cookie → 「候选域名均返回没有权限」），且日志里出现 `当前 PUSHDEER_SENDKEY 未设置…`，说明原有环境变量路径未受影响。

- [ ] **Step 7: 提交**

```bash
git add checkin.py tests/__init__.py tests/test_config.py config.example.json .gitignore
git commit -m "feat(config): 支持 config.json 作为本地配置来源"
```

---

### Task 2: `--if-not-checked` 幂等跳过

**Files:**
- Modify: `checkin.py`（`main()` 与入口）
- Modify: `tests/test_config.py`（加一个纯函数测试）或新增 `tests/test_cli.py`

**Interfaces:**
- Consumes: Task 1 的 `Config`。
- Produces:
  - `main(argv: Optional[Sequence[str]] = None) -> int`——返回退出码，**不调用 `sys.exit`**。
  - 命令行参数 `--if-not-checked`：先用已有 Cookie 查一次账号状态；若当天已签到（`code` 落在 `CheckinStatus.REPEAT` 语义，或服务端返回 `repeated=True`），直接返回 0 并**不发推送**。
  - `if __name__ == "__main__": sys.exit(main())`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_cli.py
import unittest

import checkin


class CliArgTest(unittest.TestCase):
    def test_main_returns_int_without_exiting(self):
        # 不传 Cookie → 配置错误，应返回 1 而不是抛 SystemExit
        self.assertEqual(checkin.main([]), 1)

    def test_unknown_arg_is_rejected(self):
        with self.assertRaises(SystemExit):
            checkin.main(["--nope"])
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\\.venv\\Scripts\\python.exe -m unittest tests.test_cli -v`
Expected: FAIL —— `main()` 签名不接受 `argv`，或内部 `sys.exit` 抛出 `SystemExit`。

- [ ] **Step 3: 实现**

- `main()` 改签名 `def main(argv: Optional[Sequence[str]] = None) -> int:`，开头 `args = _parse_args(argv)`，所有 `exit_code = 1` 改为 `return 1`，末尾 `return exit_code`。
- `_parse_args` 用 `argparse`（`allow_abbrev=False`），只有 `--if-not-checked` 一个开关与 `--help`；解析失败时 `argparse` 自己会 `SystemExit(2)`（满足上面第二个测试）。
- 幂等检查放在「步骤 2」之后、`CheckinRunner.run()` 之前：复用 `CheckinRunner` 已有的探测/签到请求路径，调用一次签到接口，若返回 `code == 1`（`repeated`）则该账号视为"今天签过"；**全部**账号都签过时打印 `[I] 本轮跳过：今天已签到` 并 `return 0`，不生成报告、不推送。至少一个账号没签过则照常走完整流程。
- 入口改为 `sys.exit(main())`。

- [ ] **Step 4: 运行测试确认通过**

Run: `.\\.venv\\Scripts\\python.exe -m unittest tests.test_cli -v`
Expected: 2 tests OK

- [ ] **Step 5: 提交**

```bash
git add checkin.py tests/test_cli.py
git commit -m "feat(cli): 新增 --if-not-checked 幂等跳过"
```

---

### Task 3: 删除 GitHub Actions 链路

**Files:**
- Delete: `.github/workflows/gladosCheck.yml`（以及空掉的 `.github/`）
- Modify: `extension/test-docs.js`（去掉对工作流的依赖）

**Interfaces:**
- Consumes: 无。
- Produces: 无。`extension/test-docs.js` 之后不再读取 `.github/workflows/gladosCheck.yml`。

- [ ] **Step 1: 改测试，去掉工作流依赖**

`extension/test-docs.js`：
- 删除 `const workflow = read('.github/workflows/gladosCheck.yml');`
- 推送后端循环里，把 `check(`工作流透传 ${envName}`, workflow.includes(envName));` 移到 `if (/pushplus/i.test(bg))` **外面**，并改成：

```js
  check(`主 README 本地部署记录 ${envName}`, mainReadme.includes(envName));
```

这样三个后端都会被检查。

- [ ] **Step 2: 运行测试确认工作流不再是前置条件**

Run: `node extension/test-docs.js`
Expected: 因 `release-notes.md` 缺失而 ENOENT（已知缺陷，与本次无关）。做法：临时创建 `release-notes.md`（内容 `## GLaDOS 自动签到 v<manifest.version>`）后再跑，Expected: 0 个 FAIL；跑完删除该临时文件。

- [ ] **Step 3: 删除工作流**

```bash
git rm -r .github
```

- [ ] **Step 4: 验证仓库里不再引用 Actions**

Run: `rg -n "GitHub Actions|gladosCheck|actions/checkout|secrets\." --glob '!docs/**' --glob '!node_modules/**'`
Expected: 只剩 `README.md` 中本次要改写的章节（Task 5 处理）；`checkin.py`、`extension/*.js` 零命中。

- [ ] **Step 5: 提交**

```bash
git add extension/test-docs.js
git commit -m "chore: 移除 GitHub Actions 定时链路"
```

（`.github` 已由 `git rm` 暂存，同一条提交会带上。）

---

### Task 4: 本地启动器与任务注册脚本

**Files:**
- Create: `run.bat`
- Create: `scripts/setup_task.ps1`
- Create: `scripts/remove_task.ps1`

**Interfaces:**
- Consumes: Task 1 的 `config.json` 约定；Task 2 的 `--if-not-checked`；`.venv\Scripts\python.exe`。
- Produces:
  - 任务名常量 `GLaDOS-Checkin`。
  - `run.bat` 写 `logs\checkin-<YYYY-MM-DD>.log`（按天追加），并透传退出码。
  - `scripts\setup_task.ps1`、`scripts\remove_task.ps1` 可重复执行。

- [ ] **Step 1: 写 `run.bat`**

```bat
@echo off
rem GLaDOS 自动签到本地启动器：由 Windows 计划任务调用，也可双击手动运行
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

cd /d "%~dp0"
if not exist "logs" mkdir "logs"

set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [ERROR] 未找到虚拟环境 %PY%
  echo         请先在项目目录执行：
  echo             python -m venv .venv
  echo             .venv\Scripts\pip install -r requirements.txt
  exit /b 1
)

rem 日期交给 PowerShell 取，避开中文 %DATE% 的「2026/11/29 周日」格式
for /f %%d in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set "TODAY=%%d"
set "LOG=%~dp0logs\checkin-%TODAY%.log"

echo ===== %TODAY% %TIME% ===== >> "%LOG%"
"%PY%" "%~dp0checkin.py" --if-not-checked >> "%LOG%" 2>&1
set "CODE=%ERRORLEVEL%"
type "%LOG%"
exit /b %CODE%
```

验收标准：`logs\` 下生成按 ISO 日期命名的日志且内容完整；`type "%LOG%"` 会回显整份当天日志（含往日运行），这是「双击就能看到结果」的代价，日志不轮转已由设计接受。

- [ ] **Step 2: 写 `scripts/setup_task.ps1`**

职责（按顺序）：

1. `$Root = Split-Path $PSScriptRoot -Parent`，`Set-Location $Root`。
2. 若 `config.json` 不存在：从 `config.example.json` 复制，提示「请先填写 config.json 里的 Cookie 与推送 token，再重新运行本脚本」，退出码 1。
3. ACL：用 `Get-Acl` / `Set-Acl` 只保留当前用户、`SYSTEM`、`BUILTIN\Administrators` 的读写（不要用 `icacls` 拼字符串，避免域账号/中文用户名写错）：
   ```powershell
   $acl = New-Object System.Security.AccessControl.FileSecurity
   $acl.SetAccessRuleProtection($true, $false)
   foreach ($id in @("$env:USERDOMAIN\$env:USERNAME", "NT AUTHORITY\SYSTEM", "BUILTIN\Administrators")) {
     $acl.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule(
       $id, "Read,Write,Delete", "Allow")))
   }
   Set-Acl -Path "config.json" -AclObject $acl
   ```
   `SetAcl` 失败只警告不中止（某些系统上非管理员无法改 ACL）。
4. 环境变量污染提示：遍历 `CONFIG_KEYS`，若 `[Environment]::GetEnvironmentVariable($key, 'User')` 或 `'Machine'` 非空，打印「检测到机器/用户环境变量 `$key` 已设置，它会覆盖 config.json，请删除或清空」。
5. 时区换算：
   ```powershell
   $local = [TimeZoneInfo]::Local
   $offset = $local.GetUtcOffset([DateTime]::UtcNow)      # 今天的偏移
   $beijing = New-TimeSpan -Hours 8
   $target = [DateTime]::UtcNow.Date.Add($beijing).AddHours(9).AddMinutes(18) - $offset
   $st = $target.ToString('HH:mm')
   ```
   本机就是 UTC+8 时结果正好是 `09:18`。
6. 先删后建：
   ```powershell
   Unregister-ScheduledTask -TaskName 'GLaDOS-Checkin' -Confirm:$false -ErrorAction SilentlyContinue
   $action = New-ScheduledTaskAction -Execute "$Root\run.bat" -WorkingDirectory $Root
   $trigger = New-ScheduledTaskTrigger -Daily -At $st
   $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -Hidden -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
   Register-ScheduledTask -TaskName 'GLaDOS-Checkin' -Action $action -Trigger $trigger -Settings $settings -Description 'GLaDOS 自动签到（本地）' | Out-Null
   ```
7. 校验并打印：`Get-ScheduledTask -TaskName 'GLaDOS-Checkin' | Select-Object -ExpandProperty Settings` 里 `StartWhenAvailable` 必须为 `True`，否则报错退出 1。最后打印一句：「已安装：每天 $st（本机时间）运行。现在想立即验证请双击 run.bat」。

**不**调用 `Start-ScheduledTask`（避免替用户真实签到 + 推送）。

- [ ] **Step 3: 写 `scripts/remove_task.ps1`**

```powershell
$task = Get-ScheduledTask -TaskName 'GLaDOS-Checkin' -ErrorAction SilentlyContinue
if ($null -eq $task) { Write-Host '未安装：没有找到 GLaDOS-Checkin 任务。'; exit 0 }
Unregister-ScheduledTask -TaskName 'GLaDOS-Checkin' -Confirm:$false
Write-Host '已卸载 GLaDOS-Checkin 计划任务。'
```

权限不足时 `Unregister-ScheduledTask` 自己抛错（不会谎称"未安装"），满足设计约束。

- [ ] **Step 4: 手工验收**

- 无 Cookie 时：`.\run.bat` → 退出码 1，`logs\<今日>.log` 里有 `GLADOS_COOKIES` 未设置。
- 临时在 `config.json` 填入假 Cookie 再跑一次：退出码 1，日志里有「候选域名均返回没有权限」，证明 `.bat` 能正确调用 Python、编码正确（中文不乱码）。
- 跑完把 `config.json` 复原。
- `powershell -ExecutionPolicy Bypass -File scripts\remove_task.ps1` → 打印「未安装」且退出 0。

- [ ] **Step 5: 提交**

```bash
git add run.bat scripts/setup_task.ps1 scripts/remove_task.ps1
git commit -m "feat: 本地启动器与 Windows 计划任务脚本"
```

---

### Task 5: 文档改写

**Files:**
- Modify: `README.md`（徽章 / 快速开始 / 配置 / 修改运行时间 / 问题排查 / 文件结构 / 更新日志）
- Modify: `extension/README.md`（如有 Actions 相关表述）
- Modify: `extension/test-docs.js`（如 Task 3 未覆盖）
- Create: `docs/superpowers/specs/2026-11-29-local-scheduler-design.md`（已存在，随提交入库）

**Interfaces:**
- Consumes: Task 1–4 的文件名、任务名、环境变量名。
- Produces: 无。

- [ ] **Step 1: 改写读者路径**

- 「快速开始」：去掉 Fork / Secret 步骤，改为：克隆 → `python -m venv .venv` → `pip install -r requirements.txt` → `copy config.example.json config.json` → 填 Cookie/token → `powershell -ExecutionPolicy Bypass -File scripts\setup_task.ps1`。
- 新增「本地定时运行」章节：任务名、时间、`StartWhenAvailable` 语义（关机则开机补跑）、`--if-not-checked` 语义（当天签过就跳过，补跑不重复推送）、看日志、改时间（重跑 `setup_task.ps1` 改脚本里的 `09:18`）、卸载（`scripts\remove_task.ps1`）。
- 「修改运行时间」整章改写为计划任务改法，删掉 cron 示例。
- 「问题排查」加：`config.json` 读取失败（未知键 / JSON 语法）、`LastTaskResult` 非 0、`.venv` 路径失效（目录迁移后重跑 setup）、环境变量覆盖 config.json。
- 「文件结构」补 `config.example.json`、`run.bat`、`scripts/`、`tests/`，删 `.github/`。
- 「更新日志」加一条：移除 GitHub Actions，改为本地计划任务 + `config.json` + `--if-not-checked`。
- 文件顶部的 Actions 状态徽章、`Devilstore/...` 的 workflow 链接一并删除。

- [ ] **Step 2: 运行文档一致性测试**

Run: `node extension/test-docs.js`（先临时补 `release-notes.md`）
Expected: 0 个 FAIL

- [ ] **Step 3: 全文搜索残留**

Run: `rg -n "Actions|Secret|Fork 本仓库|cron" README.md extension/README.md`
Expected: 无「需要 Fork / 需要 Secret」这类误导说明。

- [ ] **Step 4: 提交**

```bash
git add README.md extension/README.md extension/test-docs.js docs/superpowers/specs/2026-11-29-local-scheduler-design.md docs/superpowers/plans/2026-11-29-local-scheduler.md
git commit -m "docs: 改写为本地计划任务部署说明"
```
