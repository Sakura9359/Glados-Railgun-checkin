# GLaDOS 自动签到：卸载本机计划任务
# 用法：powershell -ExecutionPolicy Bypass -File scripts\remove_task.ps1

$ErrorActionPreference = 'Stop'
$TaskName = 'GLaDOS-Checkin'

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($null -eq $task) {
  Write-Host "未安装：没有找到 $TaskName 任务。"
  exit 0
}

# 权限不足时这里会抛错（不会谎称「未安装」），让用户看到真实原因
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
Write-Host "已卸载 $TaskName 计划任务。" -ForegroundColor Green
Write-Host 'config.json 与 logs\ 未删除，需要时请手动清理。'
