$ErrorActionPreference = 'Continue'
function L($s) { Write-Output $s }

$work = 'D:\Downloads\SOE888\explorer\.probe\netperf'
Set-Location $work
$csc = 'C:\Program Files\Microsoft Visual Studio\18\Community\MSBuild\Current\Bin\Roslyn\csc.exe'
$dotnet = 'C:\Program Files\dotnet\dotnet.exe'
$pwshDir = 'C:\Program Files\WindowsApps\Microsoft.PowerShell_7.7.0.0_x64__8wekyb3d8bbwe'

$dll = Join-Path $work 'bench.dll'
$src = Join-Path $work 'Program.cs'

# Verify which dlls are managed by peeking for metadata via [Reflection.AssemblyName]
$managed = New-Object System.Collections.Generic.List[string]
$native  = New-Object System.Collections.Generic.List[string]
foreach ($f in Get-ChildItem $pwshDir -Filter '*.dll') {
    try {
        $an = [System.Reflection.AssemblyName]::GetAssemblyName($f.FullName)
        if ($an) { $managed.Add($f.FullName) }
    } catch { $native.Add($f.Name) }
}
L ("managed=" + $managed.Count + " native/skipped=" + $native.Count)

$lines = New-Object System.Collections.Generic.List[string]
$lines.Add('/nologo')
$lines.Add('/target:exe')
$lines.Add('/out:"' + $dll + '"')
$lines.Add('/optimize+')
$lines.Add('/langversion:latest')
foreach ($m in $managed) { $lines.Add('/r:"' + $m + '"') }
$lines.Add('"' + $src + '"')

$rsp = Join-Path $work 'build3.rsp'
[System.IO.File]::WriteAllLines($rsp, $lines, [System.Text.Encoding]::UTF8)
L ("rsp lines=" + $lines.Count)

$so = Join-Path $work 'b3_o.txt'; $se = Join-Path $work 'b3_e.txt'
$p = Start-Process -FilePath $csc -ArgumentList ('@' + $rsp) -NoNewWindow -Wait -PassThru `
        -RedirectStandardOutput $so -RedirectStandardError $se
L ("csc exit=" + $p.ExitCode)
$o = Get-Content $so -Raw -ErrorAction SilentlyContinue
$e = Get-Content $se -Raw -ErrorAction SilentlyContinue
if ($o) { L "--- stdout ---"; ($o -split "`n") | Where-Object {$_} | Select-Object -First 12 | ForEach-Object { L ("  " + $_) } }
if ($e) { L "--- stderr ---"; ($e -split "`n") | Where-Object {$_} | Select-Object -First 12 | ForEach-Object { L ("  " + $_) } }
L ("dll exists=" + (Test-Path $dll))
if (Test-Path $dll) { L ("dll size=" + (Get-Item $dll).Length) }
