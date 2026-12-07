# One-command installer + launcher for the AMANATH print agent (Windows).
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$dir = Join-Path $env:USERPROFILE 'auto-print-agent'
New-Item -ItemType Directory -Force $dir | Out-Null

Write-Host 'Downloading latest agent...'
$zip = Join-Path $env:TEMP 'autoprint.zip'
$tmp = Join-Path $env:TEMP 'autoprint_x'
Invoke-WebRequest 'https://github.com/Ammu78666/auto-print-/archive/refs/heads/main.zip' -OutFile $zip
if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
Expand-Archive $zip $tmp -Force
Copy-Item (Join-Path $tmp 'auto-print--main\agent\*') $dir -Recurse -Force
Set-Location $dir

if (-not (Test-Path '.venv\Scripts\python.exe')) {
  Write-Host 'Creating Python environment...'
  if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv .venv } else { python -m venv .venv }
}
Write-Host 'Installing requirements...'
& .venv\Scripts\python.exe -m pip install -q -r requirements.txt

if (-not (Test-Path '.env')) {
  Write-Host ''
  Write-Host 'First-time setup (saved in .env, asked only once)'
  $url = (Read-Host 'SERVER_URL (e.g. https://auto-print-xxxx.onrender.com)').Trim().TrimEnd('/')
  $tok = (Read-Host 'AGENT_TOKEN (copy from Render > Environment)').Trim()
  Write-Host 'Printers on this PC:'
  Get-Printer | ForEach-Object { Write-Host '  -' $_.Name }
  $prn = (Read-Host 'PRINTER_NAME (exact name from list above, Enter = default printer)').Trim()
  "SERVER_URL=$url`nAGENT_TOKEN=$tok`nPRINTER_NAME=$prn`n" | Set-Content -Encoding ascii '.env'
}

Write-Host ''
Write-Host 'Starting agent. Keep this window open.'
& .venv\Scripts\python.exe agent.py
