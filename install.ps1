# Installs the `warroom` command for your user account, so that it works in any folder.
#   From a copy of this repository:  .\install.ps1
#   Without one:  irm https://raw.githubusercontent.com/sbharatwaj3/ai-agent-warroom/main/install.ps1 | iex
$ErrorActionPreference = 'Stop'

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host 'This needs uv, which also brings its own Python. Install it, open a new terminal, and run this again:'
    Write-Host '  winget install --id=astral-sh.uv -e'
    return
}

$source = 'git+https://github.com/sbharatwaj3/ai-agent-warroom'
if ($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot 'pyproject.toml'))) { $source = $PSScriptRoot }
uv tool install --force --reinstall-package crucible $source
if ($LASTEXITCODE -ne 0) { throw 'uv could not install it. Its message is above.' }

$bin = (uv tool dir --bin).Trim()
$python = Join-Path (uv tool dir).Trim() 'crucible\Scripts\python.exe'
foreach ($name in 'warroom', 'war', 'crucible') {
    $exe = Join-Path $bin "$name.exe"
    $works = $false
    try { & $exe --help *> $null; $works = $LASTEXITCODE -eq 0 } catch { }
    if (-not $works) {
        # Windows may refuse uv's small launcher because nobody has signed it. This starts the same Python without it.
        Remove-Item $exe -Force -ErrorAction SilentlyContinue
        Set-Content -Path (Join-Path $bin "$name.cmd") -Value "@`"$python`" -m crucible %*" -Encoding ascii
    }
}

if (($env:Path -split ';') -notcontains $bin) {
    uv tool update-shell
    Write-Host ''
    Write-Host 'Done. Open a NEW terminal, then type:  warroom'
} else {
    Write-Host ''
    Write-Host 'Done. Type:  warroom'
}
