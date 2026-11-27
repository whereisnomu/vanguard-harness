# Local launcher; does not alter PATH or PowerShell execution policy.
& "$PSScriptRoot\.venv\Scripts\vanguard.exe" @args
exit $LASTEXITCODE
