param(
    [string]$OutputDir = (Join-Path $PSScriptRoot "dist"),
    [string]$WorkDir = (Join-Path $PSScriptRoot "build")
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
New-Item -ItemType Directory -Force -Path $OutputDir,$WorkDir | Out-Null
python -m unittest discover -s tests
if ($LASTEXITCODE) { throw 'Tests failed' }
$OutputDir = (Resolve-Path -LiteralPath $OutputDir).Path
$WorkDir = (Resolve-Path -LiteralPath $WorkDir).Path
& "$PSScriptRoot\logger\build.bat" $OutputDir $WorkDir
if ($LASTEXITCODE) { throw 'Logger build failed' }
python tests/logger_host.py (Join-Path $OutputDir 'AAMeterLog.dll')
if ($LASTEXITCODE) { throw 'Logger integration test failed' }
python -m PyInstaller --noconfirm --clean --log-level WARN --onefile --noupx --console --name AA-Meter --specpath $WorkDir --workpath $WorkDir --distpath $OutputDir meter.py
if ($LASTEXITCODE) { throw 'Build failed' }
$report = Join-Path $WorkDir ("smoke-" + [guid]::NewGuid().ToString("N"))
& (Join-Path $OutputDir "AA-Meter.exe") examples/synthetic.txt --out $report --no-open
if ($LASTEXITCODE) { throw 'Analyzer failed' }
$demo = Get-Content -Raw -LiteralPath (Join-Path $report "summary.json") | ConvertFrom-Json
if (!$demo.demo -or $demo.valid_windows -ne 54 -or $demo.groups.Count -ne 3) { throw 'Smoke test failed' }
foreach ($group in $demo.groups) {
    if ([Math]::Abs($group.relative - 0.5) -gt 0.0001) { throw 'Bad calibration' }
}
Write-Output "PASS analyzer on 54 synthetic windows"
