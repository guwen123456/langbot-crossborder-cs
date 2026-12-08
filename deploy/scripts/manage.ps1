<#
.SYNOPSIS
    LangBot 跨境外贸 AI 客服商业交付版 - Windows PowerShell 一键运维脚本
.EXAMPLE
    .\manage.ps1 init
    .\manage.ps1 up
    .\manage.ps1 status
    .\manage.ps1 backup
    .\manage.ps1 logs
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet("init", "up", "up-postgres", "down", "restart", "status", "logs", "backup")]
    [string]$Action = "status"
)

$ErrorActionPreference = "Stop"
$DeployDir = Split-Path -Parent $PSScriptRoot
$ComposeFile = Join-Path $DeployDir "docker-compose.commercial.yaml"
$EnvFile = Join-Path $DeployDir ".env"
$EnvExample = Join-Path $DeployDir ".env.example"

function New-RandomHex([int]$ByteCount = 24) {
    $bytes = New-Object byte[] $ByteCount
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return ($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
}

function Initialize-Env {
    if (-not (Test-Path $EnvFile)) {
        Copy-Item $EnvExample $EnvFile
        $content = Get-Content $EnvFile -Raw -Encoding UTF8
        $pluginToken = New-RandomHex 24
        $boxToken = New-RandomHex 24
        $content = $content -replace "(?m)^LANGBOT_PLUGIN_RUNTIME_CONTROL_TOKEN=.*$", "LANGBOT_PLUGIN_RUNTIME_CONTROL_TOKEN=$pluginToken"
        $content = $content -replace "(?m)^LANGBOT_BOX_CONTROL_TOKEN=.*$", "LANGBOT_BOX_CONTROL_TOKEN=$boxToken"
        Set-Content -Path $EnvFile -Value $content -Encoding UTF8
        Write-Host "[已创建] $EnvFile（已自动填充随机安全密钥）" -ForegroundColor Green
    } else {
        Write-Host "[跳过] 已存在 $EnvFile" -ForegroundColor Yellow
    }

    New-Item -ItemType Directory -Force -Path (Join-Path $DeployDir "data\plugins") | Out-Null
    New-Item -ItemType Directory -Force -Path (Join-Path $DeployDir "data\plugin-runtime") | Out-Null
    New-Item -ItemType Directory -Force -Path (Join-Path $DeployDir "backups") | Out-Null
}

switch ($Action) {
    "init" {
        Initialize-Env
    }
    "up" {
        Initialize-Env
        Push-Location $DeployDir
        try { docker compose -f $ComposeFile up -d } finally { Pop-Location }
    }
    "up-postgres" {
        Initialize-Env
        Push-Location $DeployDir
        try { docker compose -f $ComposeFile --profile postgres up -d } finally { Pop-Location }
    }
    "down" {
        Push-Location $DeployDir
        try { docker compose -f $ComposeFile down } finally { Pop-Location }
    }
    "restart" {
        Push-Location $DeployDir
        try { docker compose -f $ComposeFile restart } finally { Pop-Location }
    }
    "status" {
        Push-Location $DeployDir
        try { docker compose -f $ComposeFile ps } finally { Pop-Location }
    }
    "logs" {
        Push-Location $DeployDir
        try { docker compose -f $ComposeFile logs -f --tail 100 langbot } finally { Pop-Location }
    }
    "backup" {
        $DataDir = Join-Path $DeployDir "data"
        $BackupDir = Join-Path $DeployDir "backups"
        New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
        if (-not (Test-Path $DataDir)) {
            throw "数据目录不存在: $DataDir"
        }
        $ts = Get-Date -Format "yyyyMMdd_HHmmss"
        $zipPath = Join-Path $BackupDir "langbot_data_$ts.zip"
        Compress-Archive -Path $DataDir -DestinationPath $zipPath -Force
        Write-Host "[备份完成] $zipPath" -ForegroundColor Green
    }
}
