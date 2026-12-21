# 一键打出一个「全能包」：启动器 exe + 文档 + 完整源码，全部平铺在同一层
# 用法：  .\build_packages.ps1
# 产物：
#   上级目录\发布\MASLauncher-v<版本>-win64.zip   一个包，玩家与开发者都用它
#   上级目录\github-upload\                        纯净源码目录，给 GitHub 网页拖拽用（不含 exe）
#
# 包内结构（平铺，没有 source 子目录）：
#   MASLauncher-v1.1.1-win64\
#   ├── MASLauncher.exe        双击即用
#   ├── MASLauncher.py         源码
#   ├── README.md  LICENSE  NOTICE.md  .gitignore
#   ├── 打包.bat  build_exe.ps1  build_packages.ps1
#   ├── bridge\  docs\  submods\
#
# 说明：LICENSE / NOTICE.md 只有一份，就是项目根那一份。
#   玩家解压看到它、GitHub 仓库根也是它，天然不会出现"两个版本打架"。

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$out  = Split-Path -Parent $root
$relOut = Join-Path $out "发布"
$tmp  = Join-Path $env:TEMP ("pkg_" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $relOut -Force | Out-Null

$ver = (Select-String -LiteralPath (Join-Path $root "MASLauncher.py") -Pattern '^APP_VER\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
Write-Host "版本：$ver" -ForegroundColor Cyan

$stage = Join-Path $tmp "MASLauncher-v$ver-win64"
New-Item -ItemType Directory -Path $stage -Force | Out-Null

# ---------- 1. 源码 + 文档，平铺进包根（排除本机私有配置与 exe） ----------
robocopy $root $stage /E `
    /XD dist build __pycache__ .venv .git .idea `
    /XF launcher_config.json config.json MASLauncher.exe selfcheck.txt *.pyc *.spec `
    /NFL /NDL /NJH /NJS | Out-Null

# ---------- 2. exe 也放进同一层 ----------
$exe = Join-Path $root "MASLauncher.exe"
if (Test-Path $exe) {
    Copy-Item -LiteralPath $exe -Destination $stage
} else {
    Write-Host "警告：找不到 MASLauncher.exe，包将不含启动器。" -ForegroundColor Yellow
}

# ---------- 2.5 敏感信息体检：命中就直接中止 ----------
$patterns = @(
    'C:\\+Users\\+[^\\\s"'']+',
    '[A-Z]:\\+Games',
    ('gh' + 'p_[A-Za-z0-9]{20,}'),
    ('github' + '_pat_[A-Za-z0-9_]{20,}'),
    ('s' + 'k-[A-Za-z0-9]{20,}'),
    ('ab' + 'k_[A-Za-z0-9]{8,}'),
    'AKIA[0-9A-Z]{16}',
    '192\.168\.\d+\.\d+'
)
$hits = @()
foreach ($f in (Get-ChildItem -LiteralPath $stage -Recurse -File)) {
    if ($f.Extension -in @('.png', '.jpg', '.ico', '.zip', '.exe')) { continue }
    foreach ($p in $patterns) {
        $m = Select-String -LiteralPath $f.FullName -Pattern $p -AllMatches -ErrorAction SilentlyContinue
        foreach ($x in $m) {
            $hits += ("{0}:{1}  {2}" -f $f.FullName.Substring($stage.Length + 1), $x.LineNumber, $x.Line.Trim())
        }
    }
    if ($f.Name -in @('config.json', 'launcher_config.json', 'selfcheck.txt')) {
        $hits += ("私有文件残留: " + $f.FullName.Substring($stage.Length + 1))
    }
}
if ($hits.Count -gt 0) {
    Write-Host "`n发现敏感信息，已中止打包：" -ForegroundColor Red
    $hits | ForEach-Object { Write-Host "  $_" -ForegroundColor Red }
    Remove-Item -Recurse -Force $tmp
    exit 1
}
Write-Host "敏感信息体检：0 命中。" -ForegroundColor Green

# ---------- 3. 打包 ----------
$zip = Join-Path $relOut "MASLauncher-v$ver-win64.zip"
if (Test-Path $zip) { Remove-Item -LiteralPath $zip -Force }
Compress-Archive -Path $stage -DestinationPath $zip -CompressionLevel Optimal

$sum = Join-Path $relOut "SHA256SUMS.txt"
$zj  = Split-Path $zip -Leaf
$zh  = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
@(
    "# MAS 一体化启动器 v$ver",
    "# 校验方法（Windows PowerShell）：",
    "#   Get-FileHash .\$zj -Algorithm SHA256",
    "",
    "$zh  $zj"
) | Set-Content -LiteralPath $sum -Encoding UTF8

# ---------- 4. 导出 GitHub 用的干净目录（同样平铺，只是不含 exe） ----------
$gh = Join-Path $out "github-upload"
if (Test-Path $gh) { Remove-Item -Recurse -Force $gh }
robocopy $stage $gh /E /XF MASLauncher.exe /NFL /NDL /NJH /NJS | Out-Null

# ---------- 5. 校验：包内文档与项目根逐字节一致，且 exe 不外泄到 github 目录 ----------
$ok = $true
function Chk([string]$label, [string]$a, [string]$b) {
    if (-not (Test-Path $a) -or -not (Test-Path $b)) {
        Write-Host "[缺失] $label" -ForegroundColor Red; return $false
    }
    $ha = (Get-FileHash -LiteralPath $a -Algorithm SHA256).Hash
    $hb = (Get-FileHash -LiteralPath $b -Algorithm SHA256).Hash
    if ($ha -eq $hb) { Write-Host ("[OK] {0,-26} {1}" -f $label, $ha.Substring(0,8)) -ForegroundColor Green; $true }
    else { Write-Host ("[不一致] {0}" -f $label) -ForegroundColor Red; $false }
}
Write-Host ""
foreach ($f in @("LICENSE", "NOTICE.md", "README.md")) {
    if (-not (Chk "包内 $f == 项目根" (Join-Path $stage $f) (Join-Path $root $f))) { $ok = $false }
    if (-not (Chk "github\$f == 项目根" (Join-Path $gh $f) (Join-Path $root $f))) { $ok = $false }
}
if (Test-Path (Join-Path $gh "MASLauncher.exe")) {
    Write-Host "[错误] github-upload 里混进了 exe" -ForegroundColor Red; $ok = $false
} else {
    Write-Host "[OK] github-upload 不含 exe" -ForegroundColor Green
}

Remove-Item -Recurse -Force $tmp

$stageCount = (Get-ChildItem -LiteralPath $gh -Recurse -File).Count
Write-Host ""
Write-Host ("全能包    {0}  {1:N1} MB" -f $zip, ((Get-Item $zip).Length / 1MB))
Write-Host ("GitHub 目录 {0}  {1} 文件" -f $gh, $stageCount)
if (-not $ok) { Write-Host "校验没通过，别发布。" -ForegroundColor Red; exit 1 }
Write-Host "包内文档与项目根逐字节一致。" -ForegroundColor Green
