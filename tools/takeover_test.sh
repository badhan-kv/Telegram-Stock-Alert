#!/usr/bin/env bash
# Takeover test (BACKLOG.md story 8): let the cloud copy fall asleep, stop the home copy,
# check that the database's scheduled job wakes the cloud copy.
# Usage (Git Bash):  tools/takeover_test.sh user@home-pc https://service.onrender.com
# Needs key-based SSH to the home PC, the StockAlertBot task there, and no other ping of the URL.
# Do not open the URL while it runs. Takes about 30 minutes.
# Afterwards: send /list to the bot, then start the task again with
#   ssh user@home-pc 'Start-ScheduledTask StockAlertBot'
# The task is started again automatically if the cloud copy was not awake.
set -u
host="${1:?usage: takeover_test.sh user@home-pc url}"
url="${2:?usage: takeover_test.sh user@home-pc url}"
ssh=/c/Windows/System32/OpenSSH/ssh.exe
[ -x "$ssh" ] || ssh=ssh

echo "start $(date +%T): waiting 17 minutes for the cloud copy to sleep"
sleep 1020
# Stopping the task leaves the bot process running, so end it as well.
"$ssh" -n -o BatchMode=yes "$host" 'Stop-ScheduledTask StockAlertBot; Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like "*Telegram-Stock-Alert*" } | ForEach-Object { taskkill /T /F /PID $_.ProcessId }' || echo "STOP FAILED"
echo "home copy stopped $(date +%T): waiting 13 minutes for the takeover"
sleep 780
result=$(curl -s -m 120 -o /dev/null -w '%{http_code} %{time_total}' "$url")
echo "cloud copy answered: $result (status, seconds) at $(date +%T)"
# A sleeping service needs well over 5 seconds to answer.
if ! awk -v r="$result" 'BEGIN{split(r,a," "); exit !(a[1]==200 && a[2]<5)}'; then
    echo "FAILED: the cloud copy was not awake. Starting the home copy again."
    "$ssh" -n -o BatchMode=yes "$host" 'Start-ScheduledTask StockAlertBot'
    exit 1
fi
echo "PASSED: awake. Confirm with /list, then start the home copy again."
