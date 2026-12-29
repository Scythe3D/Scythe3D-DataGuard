@echo off
setlocal
powershell -NoProfile -Command "$ports = 8000, 5173; foreach ($port in $ports) { Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Write-Host ('Stopping process ' + $_ + ' on port ' + $port); Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue } }"
echo DataGuard servers stopped. Local data is preserved in backend\data.
