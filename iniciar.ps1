param([switch]$SmokeTest,[switch]$InstallOnly)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$candidates = @()
if ($env:PAINEL_PYTHON) { $candidates += $env:PAINEL_PYTHON }
$localPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (Test-Path -LiteralPath $localPython) { $candidates += $localPython }
foreach ($name in @('python.exe','python3.exe')) {
    $command = Get-Command $name -ErrorAction SilentlyContinue
    if ($command -and $command.Source -notlike '*WindowsApps*') { $candidates += $command.Source }
}
$py = Get-Command py.exe -ErrorAction SilentlyContinue
if ($py) {
    $detected = & $py.Source -3 -c 'import sys; print(sys.executable)' 2>$null
    if ($LASTEXITCODE -eq 0) { $candidates += $detected }
}
$bundled = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
if (Test-Path -LiteralPath $bundled) { $candidates += $bundled }
$localPrograms = Join-Path $env:LOCALAPPDATA 'Programs\Python'
if (Test-Path -LiteralPath $localPrograms) {
    $candidates += @(Get-ChildItem -LiteralPath $localPrograms -Filter python.exe -Recurse -ErrorAction SilentlyContinue | ForEach-Object {$_.FullName})
}
foreach ($candidate in ($candidates | Select-Object -Unique)) {
    if (-not (Test-Path -LiteralPath $candidate)) { continue }
    try {
        & $candidate -c 'import sys,venv; assert (3,12) <= sys.version_info[:2] <= (3,13)' 2>$null
        if ($LASTEXITCODE -ne 0) { continue }
        $arguments = @((Join-Path $PSScriptRoot 'launcher.py'))
        if ($SmokeTest) { $arguments += '--smoke-test' }
        if ($InstallOnly) { $arguments += '--instalar' }
        & $candidate @arguments
        exit $LASTEXITCODE
    } catch { Write-Host $_.Exception.Message }
}
Write-Host 'Python compativel nao encontrado. Instale Python 3.12 para seu usuario em https://www.python.org/downloads/windows/ e marque Add Python to PATH. Nao e necessario administrador.'
Write-Host 'Se ja estiver instalado, defina PAINEL_PYTHON com o caminho completo de python.exe e abra novamente.'
exit 1
