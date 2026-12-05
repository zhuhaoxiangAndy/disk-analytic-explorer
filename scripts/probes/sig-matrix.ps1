$ErrorActionPreference = 'Continue'
$ST = 'C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64\signtool.exe'
$pfx = 'D:\Downloads\SOE888\explorer\.probe\signtest\dev.pfx'
$base = 'D:\Downloads\SOE888\explorer\.probe\batch\b2.exe'   # known-content rust exe
$work = 'D:\Downloads\SOE888\explorer\.probe\matrix'
New-Item -ItemType Directory -Force -Path $work | Out-Null

function Run-Exe([string]$path) {
    $so = Join-Path $work ('out_' + [guid]::NewGuid().ToString('N') + '.txt')
    $se = Join-Path $work ('err_' + [guid]::NewGuid().ToString('N') + '.txt')
    $p = Start-Process -FilePath $path -NoNewWindow -Wait -PassThru `
            -RedirectStandardOutput $so -RedirectStandardError $se
    $o = (Get-Content $so -Raw -ErrorAction SilentlyContinue)
    $e = (Get-Content $se -Raw -ErrorAction SilentlyContinue)
    if ($null -eq $o) { $o = '' }
    if ($null -eq $e) { $e = '' }
    [pscustomobject]@{
        ExitCode = $p.ExitCode
        StdOut   = $o.Trim()
        StdErr   = $e.Trim()
    }
}

function Show([string]$label, [string]$path) {
    $sig = (Get-AuthenticodeSignature $path).Status
    $r = Run-Exe $path
    $verdict = if ($r.StdOut -match 'b2-ok' -or $r.StdErr -match 'b2-ok') { 'RAN' }
               elseif ($r.StdErr -match 'blocked|Device Guard|策略') { 'BLOCKED' }
               else { 'OTHER' }
    Write-Output ("{0,-34} sig={1,-14} exit={2,-3} verdict={3}" -f $label, $sig, $r.ExitCode, $verdict)
    if ($r.StdOut) { Write-Output ("        out: " + ($r.StdOut -split "`n" | Select-Object -First 2 -join ' | ')) }
    if ($r.StdErr) { Write-Output ("        err: " + ($r.StdErr -split "`n" | Select-Object -First 2 -join ' | ')) }
    return $verdict
}

Write-Output "===== STEP 1: baseline unsigned ====="
$a = Join-Path $work 'A_unsigned.exe'
Copy-Item $base $a -Force
$vA = Show 'A_unsigned' $a

Write-Output ""
Write-Output "===== STEP 2: self-signed, root NOT trusted ====="
$b = Join-Path $work 'B_signed_untrusted.exe'
Copy-Item $base $b -Force
& $ST sign /fd sha256 /f $pfx /p test123 $b 2>&1 | Where-Object { $_ -match 'Successfully|Error' } | Write-Output
$vB = Show 'B_signed_untrusted' $b

Write-Output ""
Write-Output "===== STEP 3: copy unsigned again to test consistency ====="
$c = Join-Path $work 'C_unsigned2.exe'
Copy-Item $base $c -Force
$vC = Show 'C_unsigned2' $c

Write-Output ""
Write-Output "===== STEP 4: run the ORIGINAL cargo output in place ====="
$orig = 'D:\Downloads\SOE888\explorer\.probe\batch\target\debug\b2.exe'
$vD = Show 'D_cargo_output_inplace' $orig

Write-Output ""
Write-Output "===== STEP 5: copy signed file to a NEW name (signature intact?) ====="
$e = Join-Path $work 'E_signed_copy.exe'
Copy-Item $b $e -Force
$vE = Show 'E_signed_copy' $e

Write-Output ""
Write-Output "===== SUMMARY ====="
Write-Output ("A_unsigned           = " + $vA)
Write-Output ("B_signed_untrusted   = " + $vB)
Write-Output ("C_unsigned2          = " + $vC)
Write-Output ("D_cargo_inplace      = " + $vD)
Write-Output ("E_signed_copy        = " + $vE)

Write-Output ""
Write-Output "===== SAC state recheck ====="
$ci = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy'
Write-Output ("VerifiedAndReputablePolicyState=" + $ci.VerifiedAndReputablePolicyState)
Write-Output ("SmartAppControlState=" + (Get-MpComputerStatus).SmartAppControlState)
