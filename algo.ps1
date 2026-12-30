# Launch Algo from Windows PowerShell or from PowerShell inside WSL.
if ($env:WSL_DISTRO_NAME -and [Environment]::OSVersion.Platform -eq [PlatformID]::Unix) {
    Push-Location -LiteralPath $PSScriptRoot
    try {
        & bash ./algo @args
        exit $LASTEXITCODE
    } finally {
        Pop-Location
    }
}

if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
    [Console]::Error.WriteLine('Algo needs Windows Subsystem for Linux. In an administrator PowerShell window, run:')
    [Console]::Error.WriteLine('  wsl --install -d Ubuntu-22.04')
    [Console]::Error.WriteLine('Restart Windows, finish setting up Ubuntu, then run this script again.')
    exit 1
}

& wsl.exe --cd $PSScriptRoot --exec bash ./algo @args
exit $LASTEXITCODE
