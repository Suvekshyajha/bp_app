# Copies the databases and the kept originals into .\backups\<date_time>
& "$PSScriptRoot\backend\.venv\Scripts\python.exe" "$PSScriptRoot\backend\backup.py"
exit $LASTEXITCODE
