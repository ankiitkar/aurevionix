$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot "ai-engine\.venv\Scripts\python.exe"
if (!(Test-Path $py)) { throw "Set up ai-engine first. See RESEARCH.md" }
if (!(Test-Path "backend\.env")) { throw "Configure backend/.env first." }
if (!(Select-String -Path "backend\.env" -Pattern '^RESEARCH_KEY=.{32,}' -Quiet)) {
  throw "Set RESEARCH_KEY in backend/.env. See RESEARCH.md"
}
$engine = Start-Process -FilePath $py -ArgumentList "ai-engine/serve.py" -PassThru -NoNewWindow
try {
  pnpm run dev
} finally {
  if (!$engine.HasExited) { taskkill.exe /PID $engine.Id /T /F }
}
