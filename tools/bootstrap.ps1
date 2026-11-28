param([switch]$WithAgents)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable failed with exit code $LASTEXITCODE" }
}

Invoke-Checked 'uv' @('sync', '--frozen', '--extra', 'dev', '--extra', 'honcho', '--extra', 'voice', '--extra', 'clients')
if ($WithAgents) {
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
    if (-not (Test-Path -LiteralPath '.tools/ouroboros-env/Scripts/python.exe')) {
        Invoke-Checked 'uv' @('venv', '--python', '3.12', '.tools/ouroboros-env')
    }
    Invoke-Checked 'uv' @('pip', 'install', '--python', '.tools/ouroboros-env/Scripts/python.exe',
                          '-r', 'integrations/ouroboros.requirements.txt')
    Invoke-Checked '.venv/Scripts/python.exe' @('tools/configure-integrations.py')
    Invoke-Checked 'npm.cmd' @('ci', '--prefix', '.tools/codex', '--no-audit', '--no-fund')
    if (-not (Test-Path -LiteralPath '.tools/hermes-home/plugins/honcho')) {
        $previousHermesHome = $env:HERMES_HOME
        $env:HERMES_HOME = Join-Path (Get-Location) '.tools/hermes-home'
        try {
            Invoke-Checked '.tools/hermes-env/Scripts/hermes.exe' @('plugins', 'install', 'honcho',
                '--ref', '894b88321872e01702a1aa638ddfdde6ad60f173', '--yes-deps', '--no-enable')
        } finally {
            if ($null -eq $previousHermesHome) {
                Remove-Item Env:HERMES_HOME -ErrorAction SilentlyContinue
            } else { $env:HERMES_HOME = $previousHermesHome }
        }
    }
}
Invoke-Checked '.venv/Scripts/vanguard.exe' @('doctor')
