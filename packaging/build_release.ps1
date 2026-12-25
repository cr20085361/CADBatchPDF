# CADBatchPDF 一键离线构建与打包脚本
# 用法: powershell -ExecutionPolicy Bypass -File packaging\build_release.ps1

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "=== 1. 核对并同步内置 ODA 零依赖解码运行时 ===" -ForegroundColor Cyan
$OdaDest = Join-Path $ProjectRoot 'assets\runtime\oda'
if (-not (Test-Path (Join-Path $OdaDest 'ODAFileConverter.exe'))) {
    $OdaSource = Get-ChildItem 'C:\Program Files\ODA\ODAFileConverter*' -Directory -ErrorAction SilentlyContinue | Sort-Object Name -Descending | Select-Object -First 1
    if (-not $OdaSource) {
        throw "未找到本机 ODAFileConverter，请先安装 ODA.ODAFileConverter 或将其放入 assets\runtime\oda。"
    }
    New-Item -ItemType Directory -Force -Path $OdaDest | Out-Null
    Copy-Item -Path (Join-Path $OdaSource.FullName '*') -Destination $OdaDest -Recurse -Force
    Write-Host "已同步 ODA 运行时到 $OdaDest"
} else {
    Write-Host "内置 ODA 运行时已就绪: $OdaDest"
}

Write-Host "=== 2. 校验版本源与安装包脚本一致性 ===" -ForegroundColor Cyan
$env:PYTHONPATH = Join-Path $ProjectRoot 'src'
$VerInfo = python -c "from cad2pdf.version import APP_NAME, APP_VERSION, INSTALLER_BASENAME; print(f'{APP_NAME}|{APP_VERSION}|{INSTALLER_BASENAME}')"
$Parts = $VerInfo.Trim().Split('|')
$AppName = $Parts[0]
$AppVersion = $Parts[1]
$InstallerBase = $Parts[2]
Write-Host "目标构建版本: $AppName $AppVersion -> release\$InstallerBase.exe"

Write-Host "=== 3. 使用 PyInstaller 构建独立目录版 EXE ===" -ForegroundColor Cyan
Remove-Item -Recurse -Force (Join-Path $ProjectRoot 'build'), (Join-Path $ProjectRoot 'dist\CADBatchPDF') -ErrorAction SilentlyContinue
python -m PyInstaller --noconfirm --clean (Join-Path $ProjectRoot 'packaging\cadbatchpdf.spec')
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败 (exit=$LASTEXITCODE)" }

# 同时将 ODA 运行时复制进 dist\CADBatchPDF\runtime\oda，使 dist 目录本身即可直接独立测试/绿色运行
$DistOda = Join-Path $ProjectRoot 'dist\CADBatchPDF\runtime\oda'
New-Item -ItemType Directory -Force -Path $DistOda | Out-Null
Copy-Item -Path (Join-Path $OdaDest '*') -Destination $DistOda -Recurse -Force

Write-Host "=== 4. 使用 Inno Setup 编译标准离线安装包 ===" -ForegroundColor Cyan
$Iscc = @(
    'C:\Program Files (x86)\Inno Setup 6\ISCC.exe',
    'C:\Program Files (x86)\Inno Setup 7\ISCC.exe'
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) { throw "未找到 Inno Setup 编译器 ISCC.exe" }

& $Iscc "/DMyAppName=$AppName" "/DMyAppVersion=$AppVersion" (Join-Path $ProjectRoot 'packaging\installer.iss')
if ($LASTEXITCODE -ne 0) { throw "Inno Setup 编译失败 (exit=$LASTEXITCODE)" }

$OutInstaller = Join-Path $ProjectRoot "release\$InstallerBase.exe"
if (-not (Test-Path $OutInstaller)) { throw "未找到生成的安装包: $OutInstaller" }

$SizeMB = [Math]::Round((Get-Item $OutInstaller).Length / 1MB, 2)
Write-Host "=== 构建完成 ===" -ForegroundColor Green
Write-Host "绿色独立目录: $ProjectRoot\dist\CADBatchPDF\CADBatchPDF.exe"
Write-Host "离线安装包:   $OutInstaller ($SizeMB MB)"
