# TYMM tek tikla kurulum (Windows PowerShell). Calistirma: sag tik > "PowerShell ile calistir"
# veya:  powershell -ExecutionPolicy Bypass -File .\kur.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Fail($m) { Write-Host "HATA: $m" -ForegroundColor Red; Read-Host "Kapatmak icin Enter"; exit 1 }

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Fail "Docker yok. https://www.docker.com/products/docker-desktop adresinden Docker Desktop'i kurup acin, sonra bu betigi tekrar calistirin."
}
docker info *> $null
if ($LASTEXITCODE -ne 0) { Fail "Docker Desktop kapali. Acin, 'Engine running' gorunene kadar bekleyin, betigi tekrar calistirin." }

if (-not (Test-Path .env)) {
  $b = New-Object byte[] 24
  [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
  $pw = ([BitConverter]::ToString($b) -replace '-', '').ToLower()
  "POSTGRES_PASSWORD=$pw`nTYMM_PUBLIC_URL=http://localhost:8000`n" | Set-Content -Encoding ascii .env
  Write-Host ".env uretildi (rastgele parola)."
}

docker compose up -d --build
if ($LASTEXITCODE -ne 0) { Fail "docker compose basarisiz. Yukaridaki hatayi bana gonderin." }

Write-Host "Uygulama aciliyor, bekleniyor..."
$ok = $false
for ($i = 0; $i -lt 60; $i++) {
  try { if ((Invoke-WebRequest -UseBasicParsing http://localhost:8000/healthz -TimeoutSec 3).StatusCode -eq 200) { $ok = $true; break } } catch {}
  Start-Sleep 3
}
if (-not $ok) { docker compose logs --tail 40 app; Fail "Uygulama 3 dakikada hazir olmadi. Yukaridaki logu bana gonderin." }

Write-Host ""
Write-Host "HAZIR: http://localhost:8000/app/" -ForegroundColor Green
Write-Host "Ogretmen davet kodu / editor anahtari (yalniz ilk kurulumda yazilir):"
docker compose logs app | Select-String "ILK KURULUM|İLK KURULUM|davet|Editor|Editör"
Start-Process "http://localhost:8000/app/"
Read-Host "Kapatmak icin Enter"
