@echo off
rem GLaDOS 自动签到本地启动器：由 Windows 计划任务调用，也可双击手动运行
rem --if-not-checked：当天已签到就直接跳过，补跑时不会重复推送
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

rem 回显末尾 40 行（整份日志会随日期增长，回显全部既慢又吵）
echo ---------------- %LOG% ----------------
powershell -NoProfile -Command "Get-Content -LiteralPath '%LOG%' -Encoding utf8 -Tail 40"
echo ------------- ^(exit code %CODE%^) -------------
exit /b %CODE%
