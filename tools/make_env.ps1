# Creates the .env file of the home copy from the terminal (works over SSH, where no editor window can open).
# Usage, from the project folder:  powershell -ExecutionPolicy Bypass -File tools\make_env.ps1
# Asks for the four values and writes .env in the project folder, replacing an existing one.
# Prints the length of each value, never the value. See README, "Home PC with a cloud backup".
$file = Join-Path (Split-Path $PSScriptRoot -Parent) ".env"
$lines = foreach ($name in 'TELEGRAM_BOT_TOKEN', 'SUPABASE_URL', 'SUPABASE_KEY', 'ALLOWED_USER_ID') {
    "$name=" + (Read-Host $name).Trim()
}
# ASCII: a byte order mark would corrupt the first variable name.
$lines | Set-Content -Path $file -Encoding ascii
Get-Content $file | ForEach-Object { $n, $v = $_ -split '=', 2; "$n : $($v.Length) characters" }
