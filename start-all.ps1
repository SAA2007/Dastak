$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Starting KarobarAI Backend (FastAPI on :8000)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\backend'; .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload"

Write-Host "Starting KarobarAI Operator UI (Vite on :5173)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; npm run dev"

Write-Host "Starting KarobarAI WhatsApp Bridge (Node on :3001)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\whatsapp-bridge'; npm start"

Write-Host ""
Write-Host "Open Operator Console: http://localhost:5173" -ForegroundColor Green
Write-Host "Scan the WhatsApp QR in the WhatsApp Bridge window (or click the WA button in the header)." -ForegroundColor Yellow
