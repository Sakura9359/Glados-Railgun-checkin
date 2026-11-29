# GLaDOS 自动签到：安装/更新本机计划任务（每天北京时间 09:18 运行一次 run.bat）
# 用法：powershell -ExecutionPolicy Bypass -File scripts\setup_task.ps1
# 可重复执行：总是先卸载同名任务再重新注册。

$ErrorActionPreference = 'Stop'
$TaskName = 'GLaDOS-Checkin'
$TargetHour = 9
$TargetMinute = 18

$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root

Write-Host "[1/5] 检查运行环境"

$python = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
  Write-Host "[ERROR] 未找到虚拟环境 $python" -ForegroundColor Red
  Write-Host "        请先在项目目录执行："
  Write-Host "            python -m venv .venv"
  Write-Host '            .venv\Scripts\pip install -r requirements.txt'
  exit 1
}

Write-Host "[2/5] 检查 config.json"
$configPath = Join-Path $Root 'config.json'
if (-not (Test-Path $configPath)) {
  Copy-Item (Join-Path $Root 'config.example.json') $configPath
  Write-Host "[!] 已从 config.example.json 生成 config.json" -ForegroundColor Yellow
  Write-Host "    请先填写里面的 Cookie 与推送 token，再重新运行本脚本：" -ForegroundColor Yellow
  Write-Host "    $configPath" -ForegroundColor Yellow
  exit 1
}

# 收紧权限：只留当前用户、SYSTEM、管理员可读写（config.json 里是明文 Cookie / token）
# 用 Modify 而不是 Read,Write,Delete：后者不含「修改权限/删除子项」，带 UAC 提权的编辑器会打不开这个文件。
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
# Modify 的位掩码，用于「是否已收紧」与「读回核实」两处判断
$modifyBits = ([Security.AccessControl.FileSystemRights]'Modify').value__
try {
  # 只在需要时改动：已经收紧过就别再碰（显式重写 ACL 需要 SeSecurityPrivilege，
  # 而 Windows 在「写入 ACCESS_ALLOWED_ACE 中未出现的受保护 SID」时才校验它——
  # 首次从继承创建时不需要，之后重复写入就可能被拒，所以幂等靠这个提前返回实现）。
  $current = Get-Acl $configPath
  $granted = @($current.Access | Where-Object {
    $_.IdentityReference.Value -eq $identity -and
    $_.AccessControlType -eq 'Allow' -and
    (([int]$_.FileSystemRights -band $modifyBits) -eq $modifyBits)
  })
  if ($current.AreAccessRulesProtected -and $granted.Count -gt 0) {
    Write-Host "      config.json 权限已是收紧状态，无需改动"
  } else {
    $acl = New-Object System.Security.AccessControl.FileSecurity
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($id in @($identity, 'NT AUTHORITY\SYSTEM', 'BUILTIN\Administrators')) {
      $rule = New-Object System.Security.AccessControl.FileSystemAccessRule(
        $id, 'Modify', 'Allow')
      $acl.AddAccessRule($rule)
    }
    Set-Acl -Path $configPath -AclObject $acl
    Write-Host "      权限已收紧到：$identity、SYSTEM、Administrators（Modify）"
  }

  # 读回来核实：Set-Acl 在个别文件系统上会静默失败。
  # 不能写成 `-band Modify`：只装了「Write」的规则也会命中这个判断，等于放过了被降权的场景。
  # 这里要求 Modify 的每一位都在同一条 Allow 规则里，并确认继承已断开。
  $readBack = Get-Acl $configPath
  $ok = @($readBack.Access | Where-Object {
    $_.IdentityReference.Value -eq $identity -and
    $_.AccessControlType -eq 'Allow' -and
    (([int]$_.FileSystemRights -band $modifyBits) -eq $modifyBits)
  }).Count -gt 0
  if (-not $ok) { throw "读回的权限里没有 $identity 的完整 Modify" }
  if (-not $readBack.AreAccessRulesProtected) { throw "继承权限没有断开，其他账户可能仍能读取" }
} catch {
  Write-Host ''
  Write-Host "[!] 未能收紧 config.json 的权限（不影响签到，但文件里有明文 Cookie）：" -ForegroundColor Yellow
  Write-Host "    $($_.Exception.Message)" -ForegroundColor Yellow
  Write-Host "    处理方式：以管理员身份重开 PowerShell 运行本脚本（仅权限这一步需要提权）；" -ForegroundColor Yellow
  Write-Host "    或者手动：右键 config.json → 属性 → 安全，去掉「Users」等无关账户。" -ForegroundColor Yellow
  Write-Host ''
}

Write-Host "[3/5] 检查环境变量污染"
$poluted = @()
foreach ($key in @('GLADOS_COOKIES', 'PUSHDEER_SENDKEY', 'SERVERCHAN_SENDKEY',
                   'PUSHPLUS_TOKEN', 'GLADOS_EXCHANGE_PLAN', 'GLADOS_VERBOSE')) {
  foreach ($scope in @('User', 'Machine')) {
    $value = [Environment]::GetEnvironmentVariable($key, $scope)
    if ($value) { $poluted += "$scope\$key" }
  }
}
if ($poluted.Count -gt 0) {
  Write-Host "[!] 检测到这些环境变量已设置，它们会覆盖 config.json：" -ForegroundColor Yellow
  $poluted | ForEach-Object { Write-Host "    $_" -ForegroundColor Yellow }
  Write-Host "    如不再需要，请到「系统属性 → 环境变量」里删除，然后重开终端。" -ForegroundColor Yellow
}

Write-Host "[4/5] 计算触发时间（北京时间 09:$('{0:D2}' -f $TargetMinute)）"
# 目标时刻固定按 UTC+8 的 09:18：本机就是 UTC+8 时结果正好是 09:18；
# 其他时区按今天的 UTC 偏移换算（跨夏令时那天会差一小时，已在设计里接受）。
$tz = [TimeZoneInfo]::Local
$offset = $tz.GetUtcOffset([DateTime]::UtcNow)
$target = [DateTime]::UtcNow.Date.AddHours(8).AddHours($TargetHour).AddMinutes($TargetMinute) - $offset
$at = $target.ToString('HH:mm')
Write-Host "      本机时间 $at（时区 $($tz.Id)，UTC$($offset.ToString())）"

Write-Host "[5/5] 注册计划任务 $TaskName"
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue

$action = New-ScheduledTaskAction -Execute (Join-Path $Root 'run.bat') -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -Daily -At $at
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -Hidden `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
  -Principal $principal -Description 'GLaDOS 自动签到（本地，取代 GitHub Actions）' | Out-Null

$installed = Get-ScheduledTask -TaskName $TaskName
if (-not $installed.Settings.StartWhenAvailable) {
  Write-Host "[ERROR] 任务已创建，但 StartWhenAvailable 未生效（关机期间的补跑会失效）。" -ForegroundColor Red
  exit 1
}
if (-not $installed.Principal.UserId) {
  Write-Host "[ERROR] 任务已创建，但没有绑定运行账户（任务会一直处于 Unknown 状态无法运行）。" -ForegroundColor Red
  exit 1
}

$info = Get-ScheduledTaskInfo -TaskName $TaskName
Write-Host ''
Write-Host "已安装：$TaskName 每天 $at（本机时间）运行，错过后开机会尽快补跑。" -ForegroundColor Green
Write-Host "下次运行：$($info.NextRunTime)"
Write-Host '想立即验证：双击 run.bat（当天已签到会自动跳过，不会重复推送）。'
Write-Host '卸载：powershell -ExecutionPolicy Bypass -File scripts\remove_task.ps1'
