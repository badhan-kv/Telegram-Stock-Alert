# Keeps the home copy running: restarts it after a crash and writes bot.log.
Set-Location $PSScriptRoot
$env:BOT_ROLE = "home"
$env:PYTHONUTF8 = "1"
# Stopping the task can leave the bot running; end any leftover copy first.
Get-CimInstance Win32_Process |
    Where-Object { $_.ExecutablePath -eq "$PSScriptRoot\.venv\Scripts\python.exe" } |
    ForEach-Object { taskkill /T /F /PID $_.ProcessId | Out-Null }
while ($true) {
    if ((Test-Path bot.log) -and (Get-Item bot.log).Length -gt 5MB) { Move-Item -Force bot.log bot.old.log }
    cmd /c ".venv\Scripts\python.exe bot.py >> bot.log 2>&1"
    Start-Sleep -Seconds 30
}
