# 双击此脚本（或由 publish-to-github.bat 调用）即可把站点发布到 GitHub Pages。
# 令牌只用一次，不写入任何文件。
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONIOENCODING = "utf-8"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

$python = ""
$pythonArgs = @()
$bundled = "C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if (Test-Path $bundled) {
    $python = $bundled
} else {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $python = $cmd.Source }
    else {
        $py = Get-Command py -ErrorAction SilentlyContinue
        if ($py) { $python = $py.Source; $pythonArgs = @("-3") }
    }
}
if (-not $python) {
    Write-Host "未找到 Python，请先安装 Python 3（安装时勾选 Add python.exe to PATH），再重新双击本脚本。" -ForegroundColor Red
    Read-Host "按回车关闭窗口"
    exit 1
}

Write-Host ""
Write-Host "====== 发布辽望 / AstPrism 到 GitHub Pages ======" -ForegroundColor Cyan
Write-Host "1. 请确认已经创建好 public 仓库：astprism"
Write-Host "2. 输入你的 GitHub 用户名（就是 github.com/你的用户名 里的那一段，不是显示名或邮箱）"
$owner = (Read-Host "GitHub 用户名").Trim()
if ([string]::IsNullOrWhiteSpace($owner)) {
    Write-Host "没有输入 GitHub 用户名，已退出。" -ForegroundColor Yellow
    Read-Host "按回车关闭窗口"
    exit 1
}
Write-Host "3. 粘贴 GitHub 临时令牌（输入时不会显示），按回车"
Write-Host ""
$secure = Read-Host "GitHub 令牌" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
$token = ""
try {
    $token = ([Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)).Trim()
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}
if ([string]::IsNullOrWhiteSpace($token)) {
    Write-Host "没有输入令牌，已退出。" -ForegroundColor Yellow
    Read-Host "按回车关闭窗口"
    exit 1
}

try {
    $env:GITHUB_TOKEN = $token
    & $python @pythonArgs "$root\deploy\publish.py" --repo astprism --owner $owner
    if ($LASTEXITCODE -ne 0) {
        Write-Host ""
        Write-Host "发布没有成功。请把上面的报错内容截图或复制发给我。" -ForegroundColor Red
    } else {
        Write-Host ""
        Write-Host "发布脚本执行完毕。首次部署通常需要 1-3 分钟，之后刷新 GitHub Pages 地址。" -ForegroundColor Green
    }
} catch {
    Write-Host ("执行出错：" + $_.Exception.Message) -ForegroundColor Red
} finally {
    Remove-Item Env:GITHUB_TOKEN -ErrorAction SilentlyContinue
    Write-Host ""
    Write-Host "提醒：发布完成后请到 GitHub 设置里撤销这个临时令牌。"
}
Read-Host "按回车关闭窗口"
