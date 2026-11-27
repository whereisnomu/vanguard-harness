$env:HERMES_HOME = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\.tools\hermes-home'))
$env:PYTHONUTF8 = '1'
& "$PSScriptRoot\..\.tools\hermes-env\Scripts\hermes.exe" @args
exit $LASTEXITCODE
