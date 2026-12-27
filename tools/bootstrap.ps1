[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [switch]$WithHermes,
    [switch]$WithOuroboros,
    [switch]$WithCodex,
    [switch]$WithHermesHoncho,
    [switch]$WithHoncho,
    [switch]$WithVoice,
    [switch]$Dev,
    [switch]$WithAgents
)
$ErrorActionPreference = 'Stop'
$script:BootstrapCommand = $PSCmdlet
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    if ($script:BootstrapCommand.ShouldProcess($Executable, ($Arguments -join ' '))) {
        & $Executable @Arguments
        if ($LASTEXITCODE -ne 0) { throw "$Executable failed with exit code $LASTEXITCODE" }
    }
}

# Preserve the old bundle for callers that explicitly request it.
if ($WithAgents) {
    $WithHermes = $WithOuroboros = $WithCodex = $WithHermesHoncho = $true
    $Dev = $WithHoncho = $WithVoice = $true
}
if ($WithHermesHoncho) { $WithHermes = $true }

$syncArguments = @('sync', '--frozen', '--inexact', '--extra', 'clients')
if ($Dev) { $syncArguments += @('--extra', 'dev') }
if ($WithHoncho) { $syncArguments += @('--extra', 'honcho') }
if ($WithVoice) { $syncArguments += @('--extra', 'voice') }
Invoke-Checked 'uv' $syncArguments

if ($WithHermes) {
    Invoke-Checked '.venv/Scripts/python.exe' @('tools/fetch-upstream.py')
    $previousEnvironment = $env:UV_PROJECT_ENVIRONMENT
    $env:UV_PROJECT_ENVIRONMENT = Join-Path (Get-Location) '.tools/hermes-env'
    try {
        Invoke-Checked 'uv' @('sync', '--project', '.tools/sources/hermes-release', '--frozen',
                              '--no-dev', '--no-default-groups', '--python', '3.14')
    } finally {
        if ($null -eq $previousEnvironment) {
            Remove-Item Env:UV_PROJECT_ENVIRONMENT -ErrorAction SilentlyContinue
        } else { $env:UV_PROJECT_ENVIRONMENT = $previousEnvironment }
    }
    Invoke-Checked '.venv/Scripts/python.exe' @('tools/configure-integrations.py', '--hermes')
}
if ($WithOuroboros) {
    if (-not (Test-Path -LiteralPath '.tools/ouroboros-env/Scripts/python.exe')) {
        Invoke-Checked 'uv' @('venv', '--python', '3.12', '.tools/ouroboros-env')
    }
    Invoke-Checked 'uv' @('pip', 'install', '--python', '.tools/ouroboros-env/Scripts/python.exe',
                          '-r', 'integrations/ouroboros.requirements.txt')
    Invoke-Checked '.venv/Scripts/python.exe' @('tools/configure-integrations.py', '--ouroboros')
}
if ($WithCodex) {
    Invoke-Checked '.venv/Scripts/python.exe' @('tools/configure-integrations.py', '--codex')
    Invoke-Checked 'npm.cmd' @('ci', '--prefix', '.tools/codex', '--no-audit', '--no-fund')
}
if ($WithHermesHoncho -and -not (Test-Path -LiteralPath '.tools/hermes-home/plugins/honcho')) {
    $previousHermesHome = $env:HERMES_HOME
    $env:HERMES_HOME = Join-Path (Get-Location) '.tools/hermes-home'
    try {
        Invoke-Checked '.tools/hermes-env/Scripts/hermes.exe' @('plugins', 'install', 'honcho',
            '--ref', '894b88321872e01702a1aa638ddfd6ad60f173', '--yes-deps', '--no-enable')
    } finally {
        if ($null -eq $previousHermesHome) {
            Remove-Item Env:HERMES_HOME -ErrorAction SilentlyContinue
        } else { $env:HERMES_HOME = $previousHermesHome }
    }
}
Invoke-Checked '.venv/Scripts/vanguard.exe' @('doctor')
