Get-Process ngrok -ErrorAction SilentlyContinue | Stop-Process -Force
# found by their command line: Windows lets several servers share a port and does not always list them
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*runserver*" -or $_.CommandLine -like "*process_sla*" -or $_.CommandLine -like "*run_scheduler*" -or $_.CommandLine -like "*main2.py*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
foreach ($port in 8000, 8081) {
  Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
}
docker stop govnitnidhi-postgres | Out-Null
Write-Host "Stopped Django, scheduler, phone line, ngrok and Postgres."
