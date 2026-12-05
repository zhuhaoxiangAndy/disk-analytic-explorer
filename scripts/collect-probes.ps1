$ErrorActionPreference = 'Stop'
$root = 'D:\Downloads\SOE888\explorer'
$src  = Join-Path $root '.probe'
$dst  = Join-Path $root 'scripts\probes'
New-Item -ItemType Directory -Force -Path $dst | Out-Null

# Probe scripts worth keeping: they document how each conclusion in
# recon/ was reached and can be re-run to verify it.
$keep = @(
    'ui-probe.ps1',        # WPF / WinForms / Add-Type / P-Invoke availability
    'wpf-test.ps1',        # real WPF window rendering
    'sig-matrix.ps1',      # self-signing experiment matrix
    'netperf-test.ps1',    # dotnet host attempt
    'csc-test3.ps1',       # Roslyn compile attempt
    'struct_check.py',     # Win32 struct layout verification
    'capture_window.py',   # PrintWindow screenshot helper
    'test_usn3.py',        # working USN journal read
    'test_scan3.py',       # serial vs parallel scan equivalence
    'test_dedupe.py',      # duplicate detection fixtures
    'test_index.py',       # index + snapshot round trip
    'test_growth.py'       # snapshot growth comparison
)

$moved = 0
foreach ($name in $keep) {
    $s = Join-Path $src $name
    if (Test-Path $s) {
        $d = Join-Path $dst $name
        Move-Item -LiteralPath $s -Destination $d -Force
        Write-Output ("moved  " + $name)
        $moved++
    } else {
        Write-Output ("skip   " + $name + " (not found)")
    }
}
Write-Output ("total moved: " + $moved)
