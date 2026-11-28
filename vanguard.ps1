# Local launcher; does not alter PATH or PowerShell execution policy.
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
[Console]::InputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
& "$PSScriptRoot\.venv\Scripts\vanguard.exe" @args
exit $LASTEXITCODE
