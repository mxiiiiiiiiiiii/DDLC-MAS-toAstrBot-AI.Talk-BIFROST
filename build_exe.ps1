# 打包 MASLauncher.exe
# 用法：右键「使用 PowerShell 运行」，或在项目根目录执行  .\build_exe.ps1
# 产物：dist\MASLauncher.exe（单文件，双击即开，不需要装 Python 运行）

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Find-Python {
    $cands = @()
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) {
        try { $cands += (& py -c "import sys;print(sys.executable)" 2>$null) } catch {}
    }
    foreach ($v in @("Python314", "Python313", "Python312", "Python311", "Python310")) {
        $cands += "$env:LOCALAPPDATA\Programs\Python\$v\python.exe"
        $cands += "C:\$v\python.exe"
    }
    $cands += (Get-Command python -ErrorAction SilentlyContinue).Source
    foreach ($c in $cands) {
        if (-not $c -or -not (Test-Path $c)) { continue }
        & $c -c "import tkinter, venv" 2>$null
        if ($LASTEXITCODE -eq 0) { return $c }
    }
    return $null
}

$py = Find-Python
if (-not $py) {
    Write-Host "[X] 没找到带 tkinter 的 Python 3.10+，先装 python.org 版本（勾选 tcl/tk）。" -ForegroundColor Red
    exit 1
}
Write-Host "使用 Python：$py"

& $py -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "安装 PyInstaller ..."
    & $py -m pip install --upgrade pyinstaller -i https://pypi.tuna.tsinghua.edu.cn/simple --disable-pip-version-check
}

Write-Host "开始打包 ..."
& $py -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name MASLauncher --distpath .\dist --workpath .\build --specpath . .\MASLauncher.py

if ($LASTEXITCODE -ne 0) {
    Write-Host "[X] 打包失败，看上面的报错。" -ForegroundColor Red
    exit 1
}

$exe = Join-Path $PSScriptRoot "dist\MASLauncher.exe"
if (Test-Path $exe) {
    $mb = [math]::Round((Get-Item $exe).Length / 1MB, 1)
    Write-Host ""
    Write-Host "[OK] 已生成：$exe（$mb MB）" -ForegroundColor Green
    Write-Host "     把这个 exe 放到项目根目录（和 bridge 文件夹同级）就能直接用。"
} else {
    Write-Host "[X] 没找到生成的 exe。" -ForegroundColor Red
}
