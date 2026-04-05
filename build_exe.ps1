$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

Remove-Item -LiteralPath "$root\\build_release","$root\\release" -Recurse -Force -ErrorAction SilentlyContinue
py -3.12 -m PyInstaller --noconfirm --clean --distpath "$root\\release" --workpath "$root\\build_release" prompt_refinery.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

Write-Host ""
Write-Host "Build complete:"
Write-Host "  $root\\release\\PromptRefinery.exe"
