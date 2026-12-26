$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Invoke-AVXStep {
  param([string]$Program, [string[]]$Arguments)
  & $Program @Arguments
  if ($LASTEXITCODE -ne 0) { throw "Command failed. Check the output above." }
}
if (-not (Get-Command pnpm.cmd -ErrorAction SilentlyContinue)) { throw 'Install pnpm first with npm.cmd install --global pnpm@10.33.4' }
Invoke-AVXStep 'pnpm.cmd' @('install','--frozen-lockfile')
Push-Location backend
try { Invoke-AVXStep 'node.exe' @('configure.mjs') } finally { Pop-Location }
Invoke-AVXStep 'pnpm.cmd' @('run','p:deploy')
Invoke-AVXStep 'pnpm.cmd' @('build')
Invoke-AVXStep 'pnpm.cmd' @('run','p:seed')
Write-Host 'Ready. Run .\Start.cmd'
