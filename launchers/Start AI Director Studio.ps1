param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
foreach ($service in @(
    # Avoid exhausting Windows host buffers across long batches of full-size collages.
    @{ Folder='C:\AI\ComfyUI-Ideogram'; Port=8189; Extra=' --cache-none --disable-pinned-memory' },
    # Release cached tensors between H3 stages so Final fits on this 16 GB GPU.
    # Avoid Windows error 1450 while staging H3's text encoder into pinned host buffers.
    @{ Folder='C:\AI\ComfyUI'; Port=8188; Extra=' --cache-none --disable-pinned-memory' }
)) {
    $port = $service.Port
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        Write-Output "Port $port is already in use. Skipping startup."
        continue
    }
    $folder = $service.Folder
    New-Item -ItemType Directory -Force -Path "$folder\logs" | Out-Null
    $log = Join-Path $folder ("logs\studio_" + (Get-Date -Format 'yyyyMMdd_HHmmss'))
    $arguments = "-s ComfyUI\main.py --windows-standalone-build --disable-auto-launch --port $port" + $service.Extra
    $process = Start-Process -FilePath "$folder\python_embeded\python.exe" -WorkingDirectory $folder -ArgumentList $arguments -WindowStyle Hidden -RedirectStandardError "$log.err" -RedirectStandardOutput "$log.out" -PassThru
    Write-Output "Starting $port with PID $($process.Id). Log $log.err"
}
if (!(Get-Process ollama -ErrorAction SilentlyContinue) -and (Get-Command ollama.exe -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath (Get-Command ollama.exe).Source -ArgumentList 'serve' -WindowStyle Hidden
}
$base = 'http://127.0.0.1:8188'
$deadline = (Get-Date).AddMinutes(3)
do {
    try {
        $engine = (Invoke-RestMethod "$base/ads/api/engines" -TimeoutSec 10).ideogram
        if ($engine.ready) {
            Write-Output "Studio and Ideogram 4.6 Dev are ready."
            if (!$NoBrowser) { Start-Process "$base/?ads=1" }
            exit 0
        }
        $reason = $engine.why
    } catch { $reason = $_.Exception.Message }
    Start-Sleep -Seconds 3
} while ((Get-Date) -lt $deadline)
throw "Studio or Ideogram did not start. Check the logs in C:\AI\ComfyUI\logs and C:\AI\ComfyUI-Ideogram\logs. $reason"
