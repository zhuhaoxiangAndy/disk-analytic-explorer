$ErrorActionPreference = 'Continue'
$script:lines = New-Object System.Collections.Generic.List[string]
function Add-Line([string]$s) { $script:lines.Add($s) }

# ---------- TEST 1: real WPF window actually displays ----------
Add-Line "=== TEST 1: WPF window display ==="
try {
    Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase
    $xaml = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="SOE Explorer Probe" Height="300" Width="500"
        WindowStartupLocation="CenterScreen">
  <Grid>
    <TextBlock x:Name="Txt" Text="probing..." FontSize="20"
               HorizontalAlignment="Center" VerticalAlignment="Center"/>
  </Grid>
</Window>
'@
    $reader = New-Object System.Xml.XmlNodeReader ([xml]$xaml)
    $win = [Windows.Markup.XamlReader]::Load($reader)
    $win.FindName('Txt').Text = "WPF-REAL-WINDOW-OK"

    $script:shown = $false
    $timer = New-Object System.Windows.Threading.DispatcherTimer
    $timer.Interval = [TimeSpan]::FromMilliseconds(1200)
    $timer.Add_Tick({
        $script:shown = $true
        $script:lines.Add("window.IsVisible=" + $win.IsVisible)
        $script:lines.Add("window.ActualWidth=" + [int]$win.ActualWidth)
        $timer.Stop()
        $win.Close()
    })
    $timer.Start()
    [void]$win.ShowDialog()
    Add-Line "ShowDialog returned; rendered=$script:shown"
} catch {
    Add-Line ("FAIL TEST1 :: " + $_.Exception.Message)
}

# ---------- TEST 2: in-memory C# class doing real work ----------
Add-Line ""
Add-Line "=== TEST 2: in-memory C# + P/Invoke disk enum ==="
try {
    Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
public static class DiskProbe {
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool GetVolumeInformationW(string root, StringBuilder name, int nameSize,
        out uint serial, out uint maxComp, out uint flags, StringBuilder fsName, int fsSize);
    public static string Info(string root) {
        var n = new StringBuilder(261); var f = new StringBuilder(261);
        uint s, m, fl;
        bool ok = GetVolumeInformationW(root, n, 261, out s, out m, out fl, f, 261);
        return root + " ok=" + ok + " fs=" + f + " label=" + n;
    }
}
'@
    Add-Line ([DiskProbe]::Info("D:\"))
    Add-Line ([DiskProbe]::Info("E:\"))
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $count = [System.IO.Directory]::EnumerateFiles("D:\Downloads", "*", [System.IO.SearchOption]::AllDirectories) | Measure-Object | Select-Object -ExpandProperty Count
    $sw.Stop()
    Add-Line ("EnumerateFiles D:\Downloads count=$count ms=" + $sw.ElapsedMilliseconds)
} catch {
    Add-Line ("FAIL TEST2 :: " + $_.Exception.Message)
}

# ---------- TEST 3: memory baseline ----------
Add-Line ""
Add-Line "=== TEST 3: memory ==="
$p = Get-Process -Id $PID
Add-Line ("WorkingSetMB=" + [math]::Round($p.WorkingSet64/1MB,1))
Add-Line ("PrivateMB=" + [math]::Round($p.PrivateMemorySize64/1MB,1))

$script:lines -join "`n"
