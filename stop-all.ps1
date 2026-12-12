Write-Host "Stopping Karobar Desk processes (Backend :8000, Frontend :5173, WhatsApp Bridge :3001)..." -ForegroundColor Yellow

$ports = @(8000, 5173, 3001)
foreach ($p in $ports) {
    $conns = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        try {
            Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue
            Write-Host "Stopped PID $($c.OwningProcess) on port $p" -ForegroundColor Green
        } catch {}
    }
}
Write-Host "Done. Run .\start-all.ps1 to restart." -ForegroundColor Cyan
