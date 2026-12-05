$ErrorActionPreference = 'Continue'

$script:lines = New-Object System.Collections.Generic.List[string]

function Add-Line([string]$s) { $script:lines.Add($s) }

function Test-Step($name, [scriptblock]$block) {
    try {
        $r = & $block
        Add-Line ("OK   " + $name + " :: " + $r)
    } catch {
        Add-Line ("FAIL " + $name + " :: " + $_.Exception.Message)
    }
}

Add-Line "=== HOST ==="
Add-Line ("PSVersion=" + $PSVersionTable.PSVersion + " Edition=" + $PSVersionTable.PSEdition)
Add-Line ("LanguageMode=" + $ExecutionContext.SessionState.LanguageMode)
Add-Line ("Process=" + [System.Diagnostics.Process]::GetCurrentProcess().ProcessName)

Add-Line ""
Add-Line "=== ROUTE A: WPF ==="
Test-Step "load PresentationFramework" { Add-Type -AssemblyName PresentationFramework; "loaded" }
Test-Step "create Window" {
    $w = New-Object System.Windows.Window
    $w.Title = "probe"
    $t = $w.GetType().FullName
    $w.Close()
    "type=" + $t
}
Test-Step "create Button+Panel" {
    $b = New-Object System.Windows.Controls.Button
    $p = New-Object System.Windows.Controls.StackPanel
    $p.Children.Add($b) | Out-Null
    "children=" + $p.Children.Count
}

Add-Line ""
Add-Line "=== ROUTE B: WinForms ==="
Test-Step "load System.Windows.Forms" { Add-Type -AssemblyName System.Windows.Forms; "loaded" }
Test-Step "create Form" {
    $f = New-Object System.Windows.Forms.Form
    $t = $f.GetType().FullName
    $f.Dispose()
    "type=" + $t
}

Add-Line ""
Add-Line "=== ROUTE C: in-memory C# compile ==="
Test-Step "Add-Type C#" {
    Add-Type -TypeDefinition 'public static class Probe { public static string Hello() { return "csharp-inmemory-ok"; } }' -Language CSharp
    [Probe]::Hello()
}

Add-Line ""
Add-Line "=== ROUTE D: P/Invoke user32 ==="
Test-Step "user32 GetSystemMetrics" {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class NativeProbe {
    [DllImport("user32.dll")] public static extern int GetSystemMetrics(int i);
    [DllImport("kernel32.dll")] public static extern uint GetLogicalDrives();
}
'@
    "screenWidth=" + [NativeProbe]::GetSystemMetrics(0) + " drives=0x" + [NativeProbe]::GetLogicalDrives().ToString("X")
}

Add-Line ""
Add-Line "=== ROUTE E: python native window via ctypes ==="
Test-Step "python ctypes user32 MessageBox-less window class" {
    $py = @'
import ctypes
u = ctypes.WinDLL("user32", use_last_error=True)
k = ctypes.WinDLL("kernel32", use_last_error=True)
u.GetSystemMetrics.restype = ctypes.c_int
k.GetLogicalDrives.restype = ctypes.c_uint
print("pyok screen=%d drives=0x%X" % (u.GetSystemMetrics(0), k.GetLogicalDrives()))
'@
    $py | python -
}

$script:lines -join "`n"
