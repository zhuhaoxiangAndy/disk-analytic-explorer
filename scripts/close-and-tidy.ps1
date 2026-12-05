$ErrorActionPreference = 'SilentlyContinue'

# Close the explorer window gracefully (equivalent to clicking the X).
$procs = Get-Process pythonw | Where-Object { $_.MainWindowTitle -eq 'SOE Explorer' }
foreach ($p in $procs) {
    Write-Output ("closing pid=" + $p.Id + " title=" + $p.MainWindowTitle)
    [void]$p.CloseMainWindow()
}
Start-Sleep -Milliseconds 800

$left = Get-Process pythonw | Where-Object { $_.MainWindowTitle -eq 'SOE Explorer' }
Write-Output ("remaining explorer windows: " + @($left).Count)

# Archive probe binaries into .del instead of deleting them.
$root = 'D:\Downloads\SOE888\explorer'
$del = Join-Path $root '.del'
New-Item -ItemType Directory -Force -Path $del | Out-Null
foreach ($name in @('h2.exe', 'pycopy.exe', 'signed-test.exe')) {
    $src = Join-Path $root $name
    if (Test-Path $src) {
        Move-Item -Path $src -Destination (Join-Path $del $name) -Force
        Write-Output ("archived " + $name)
    }
}
