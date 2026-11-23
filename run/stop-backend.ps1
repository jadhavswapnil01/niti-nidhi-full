Get-Process ngrok -ErrorAction SilentlyContinue | Stop-Process -Force
# found by their command line: Windows lets several servers share a port and does not always list them
# (translate_worker: the continuous translation; translate_content: a bulk run started by hand. Both pick up where
# they stopped when run again.)
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*runserver*" -or $_.CommandLine -like "*process_sla*" -or $_.CommandLine -like "*run_scheduler*" -or $_.CommandLine -like "*main2.py*" -or $_.CommandLine -like "*translator*server.py*" -or $_.CommandLine -like "*translate_content*" -or $_.CommandLine -like "*translate_worker*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
# anything still listening on the ports; just-stopped servers can show up for a moment as process 0 (Idle) or 4 (System)
foreach ($port in 8000, 8081, 8090) {
  Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.OwningProcess -gt 4 } |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
}
docker stop govnitnidhi-postgres | Out-Null
docker stop nitinidhi-chain *> $null  # the local blockchain saves its state when it stops
Write-Host "Stopped Django, scheduler, translator, phone line, ngrok, Postgres and the local blockchain."
