$env:OUROBOROS_TELEMETRY = '0'
$env:PYTHONUTF8 = '1'
& "$PSScriptRoot\..\.tools\ouroboros-env\Scripts\ooo.exe" @args
exit $LASTEXITCODE
