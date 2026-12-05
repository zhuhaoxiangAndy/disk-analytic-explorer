$ErrorActionPreference = 'Continue'
$work = 'D:\Downloads\SOE888\explorer\.probe\netperf'
New-Item -ItemType Directory -Force -Path $work | Out-Null
Set-Location $work

$script:log = New-Object System.Collections.Generic.List[string]
function L($s) { $script:log.Add($s); Write-Output $s }

L "=== ENV ==="
L ("pwsh=" + (Get-Process -Id $PID).Path)
L ("dotnet=" + (Get-Command dotnet -ErrorAction SilentlyContinue).Source)
$dn = 'C:\Program Files\dotnet\dotnet.exe'
L ("dotnetExists=" + (Test-Path $dn))
if (Test-Path $dn) {
    $s = (Get-AuthenticodeSignature $dn).Status
    L ("dotnetSig=" + $s)
}
L ("runtimes:")
& dotnet --list-runtimes 2>&1 | ForEach-Object { L ("  " + $_) }

# ---- locate Roslyn csc.dll inside pwsh install ----
L ""
L "=== locate Roslyn compiler ==="
$pwshDir = Split-Path (Get-Process -Id $PID).Path -Parent
L ("pwshDir=" + $pwshDir)
$csc = $null
$candidates = @()
$candidates += Get-ChildItem $pwshDir -Filter 'Microsoft.CodeAnalysis.CSharp.dll' -ErrorAction SilentlyContinue
if (-not $candidates) {
    $candidates += Get-ChildItem (Split-Path $pwshDir -Parent) -Filter 'Microsoft.CodeAnalysis.CSharp.dll' -Recurse -ErrorAction SilentlyContinue
}
foreach ($c in $candidates) { L ("  found: " + $c.FullName) }
if ($candidates) { $csc = $candidates[0].FullName }
L ("cscAsm=" + $csc)

# ---- write C# source: console app that does a benchmark ----
L ""
L "=== write C# source ==="
$csSource = @'
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;

public static class Program
{
    public static int Main(string[] args)
    {
        Console.WriteLine("CSHARP-EXEC-OK");
        Console.WriteLine("runtime=" + Environment.Version);
        Console.WriteLine("rid=" + System.Runtime.InteropServices.RuntimeInformation.RuntimeIdentifier);

        string root = args.Length > 0 ? args[0] : @"D:\Downloads";
        var sw = Stopwatch.StartNew();
        long files = 0, dirs = 0, bytes = 0;
        var stack = new Stack<string>();
        stack.Push(root);
        while (stack.Count > 0)
        {
            string d = stack.Pop();
            try
            {
                foreach (var sub in Directory.EnumerateDirectories(d))
                {
                    stack.Push(sub);
                    dirs++;
                }
                foreach (var f in Directory.EnumerateFiles(d))
                {
                    files++;
                    try { bytes += new FileInfo(f).Length; } catch { }
                }
            }
            catch { }
        }
        sw.Stop();
        Console.WriteLine($"root={root}");
        Console.WriteLine($"files={files} dirs={dirs} bytes={bytes}");
        Console.WriteLine($"elapsedMs={sw.ElapsedMilliseconds}");
        double rate = sw.Elapsed.TotalSeconds > 0 ? files / sw.Elapsed.TotalSeconds : 0;
        Console.WriteLine($"filesPerSec={rate:F0}");
        return 0;
    }
}
'@
$csPath = Join-Path $work 'Program.cs'
Set-Content -Path $csPath -Value $csSource -Encoding UTF8
L ("wrote " + $csPath)

# ---- compile using Roslyn via dotnet? need csc. Try Add-Type first for a DLL ----
L ""
L "=== attempt: compile with Add-Type -OutputType ConsoleApplication (control) ==="
$exeOut = Join-Path $work 'bench_exe.exe'
$refs = @()
foreach ($a in [AppDomain]::CurrentDomain.GetAssemblies()) {
    try { if ($a.Location) { $refs += $a.Location } } catch {}
}
$refs += (Join-Path $pwshDir 'System.Runtime.dll')
$refs = $refs | Where-Object { $_ } | Sort-Object -Unique
try {
    Add-Type -Path $csPath -OutputAssembly $exeOut -OutputType ConsoleApplication -ReferencedAssemblies $refs -ErrorAction Stop
    L ("exe built: " + $exeOut + " size=" + (Get-Item $exeOut).Length)
} catch {
    L ("exe build FAILED: " + $_.Exception.Message)
}

L ""
L "=== attempt: compile as DLL (library) ==="
$dllOut = Join-Path $work 'bench.dll'
try {
    Add-Type -Path $csPath -OutputAssembly $dllOut -OutputType ConsoleApplication -ReferencedAssemblies $refs -ErrorAction Stop
    L ("dll-out built: " + $dllOut + " size=" + (Get-Item $dllOut).Length)
} catch {
    L ("dll build FAILED: " + $_.Exception.Message)
}

# ---- runtimeconfig ----
$rc = @'
{
  "runtimeOptions": {
    "tfm": "net9.0",
    "framework": { "name": "Microsoft.NETCore.App", "version": "9.0.0" },
    "configProperties": { "System.Runtime.TieredPGO": true }
  }
}
'@
Set-Content -Path (Join-Path $work 'bench.runtimeconfig.json') -Value $rc -Encoding UTF8
Set-Content -Path (Join-Path $work 'bench_exe.runtimeconfig.json') -Value $rc -Encoding UTF8

L ""
L "=== TEST: run exe directly (expect BLOCKED) ==="
try {
    $o = & $exeOut 'D:\Downloads' 2>&1 | Out-String
    L ("exe stdout: " + ($o.Trim() -split "`n" | Select-Object -First 3 -join ' | '))
} catch {
    L ("exe run error: " + $_.Exception.Message)
}

L ""
L "=== TEST: dotnet exec bench.dll (KEY TEST) ==="
if (Test-Path $dllOut) {
    $p = Start-Process -FilePath $dn -ArgumentList @('exec', $dllOut, 'D:\Downloads') -NoNewWindow -Wait -PassThru `
        -RedirectStandardOutput (Join-Path $work 'o.txt') -RedirectStandardError (Join-Path $work 'e.txt')
    L ("exit=" + $p.ExitCode)
    L "--- stdout ---"
    Get-Content (Join-Path $work 'o.txt') -ErrorAction SilentlyContinue | ForEach-Object { L ("  " + $_) }
    L "--- stderr ---"
    Get-Content (Join-Path $work 'e.txt') -ErrorAction SilentlyContinue | ForEach-Object { L ("  " + $_) }
} else {
    L "no dll to run"
}

L ""
L "=== TEST: dotnet exec bench_exe.exe (control) ==="
$p2 = Start-Process -FilePath $dn -ArgumentList @('exec', $exeOut, 'D:\Downloads') -NoNewWindow -Wait -PassThru `
    -RedirectStandardOutput (Join-Path $work 'o2.txt') -RedirectStandardError (Join-Path $work 'e2.txt')
L ("exit=" + $p2.ExitCode)
Get-Content (Join-Path $work 'o2.txt') -ErrorAction SilentlyContinue | Select-Object -First 4 | ForEach-Object { L ("  out: " + $_) }
Get-Content (Join-Path $work 'e2.txt') -ErrorAction SilentlyContinue | Select-Object -First 6 | ForEach-Object { L ("  err: " + $_) }

$script:log -join "`n" | Out-Null
