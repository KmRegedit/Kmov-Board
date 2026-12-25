param(
    [string]$Python = "",
    [string]$InnoCompiler = "",
    [switch]$SkipInstaller
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    if (-not $Python) {
        $venvPython = Join-Path $root ".venv\Scripts\python.exe"
        if (Test-Path $venvPython) { $Python = $venvPython } else { $Python = "python" }
    }
    & $Python -m PyInstaller --version
    if ($LASTEXITCODE -ne 0) { throw "Hãy cài requirements-build.txt trước." }
    & $Python installer/generate_icon.py
    if ($LASTEXITCODE -ne 0) { throw "Không tạo được icon." }
    & $Python -m PyInstaller --noconfirm --windowed --onedir --name KMOVBoard --icon assets/icons/app.ico --add-data "assets;assets" --paths src --collect-all resvg_py --collect-all pymupdf main.py
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller thất bại." }
    if (-not $SkipInstaller) {
        if (-not $InnoCompiler) {
            $candidates = @(
                (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
                (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
                (Join-Path $env:LOCALAPPDATA "Inno Setup 6\ISCC.exe")
            )
            $InnoCompiler = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
            if (-not $InnoCompiler) {
                $command = Get-Command ISCC.exe -ErrorAction SilentlyContinue
                if ($command) { $InnoCompiler = $command.Source }
            }
        }
        if (-not $InnoCompiler) { throw "Chưa tìm thấy Inno Setup 6. Dùng -InnoCompiler đường_dẫn_ISCC.exe." }
        & $InnoCompiler installer/KMOVBoard.iss
        if ($LASTEXITCODE -ne 0) { throw "Inno Setup thất bại." }
    }
} finally {
    Pop-Location
}
