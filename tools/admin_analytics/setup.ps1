$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        # Scoped install/cache; no PATH or system Python changes.
        $env:UV_PYTHON_INSTALL_DIR = Join-Path $PSScriptRoot '../../.local-tools/python'
        $env:UV_CACHE_DIR = Join-Path $PSScriptRoot '../../.local-tools/uv-cache'
        uv python install 3.12
        if ($LASTEXITCODE -ne 0) { throw 'Python installation failed' }
        uv venv --python 3.12 .venv
        if ($LASTEXITCODE -ne 0) { throw 'venv creation failed' }
        uv pip sync --python .venv/Scripts/python.exe requirements.txt
    } else {
        py -3.12 -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 or uv first (README).' }
        & .venv/Scripts/python.exe -m pip install -r requirements.txt
    }
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
} finally { Pop-Location }
