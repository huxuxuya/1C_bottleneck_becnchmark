<#
.SYNOPSIS
  Opens a 1C File IB on Windows, resizes the window to target resolutions,
  and captures PNG screenshots of the rendered form for CI PR dashboards.
.NOTES
  Compatible with Windows PowerShell 5.1.
  Non-fatal if the runner has no interactive desktop session.
#>
param(
  [Parameter(Mandatory = $true)][string]$V8Exe,
  [Parameter(Mandatory = $true)][string]$IbPath,
  [Parameter(Mandatory = $true)][string]$OutDir,
  [int]$StartupTimeoutSeconds = 60,
  [int]$RenderWaitSeconds = 8,
  [string[]]$Sizes = @("1280x720", "1440x900"),
  [switch]$CaptureTabs
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $V8Exe)) { throw "1cv8.exe not found: $V8Exe" }
if (-not (Test-Path $IbPath)) { throw "File IB not found: $IbPath" }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

Add-Type -AssemblyName System.Windows.Forms, System.Drawing
if (-not ("Win32Shot" -as [type])) {
  Add-Type @"
using System;
using System.Runtime.InteropServices;

public static class Win32Shot {
  [StructLayout(LayoutKind.Sequential)]
  public struct RECT {
    public int Left;
    public int Top;
    public int Right;
    public int Bottom;
  }

  [DllImport("user32.dll")]
  public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);

  [DllImport("user32.dll")]
  public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);

  [DllImport("user32.dll")]
  public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

  [DllImport("user32.dll")]
  public static extern bool SetForegroundWindow(IntPtr hWnd);

  [DllImport("user32.dll")]
  public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdcBlt, uint nFlags);

  [DllImport("user32.dll")]
  public static extern bool SetCursorPos(int X, int Y);

  [DllImport("user32.dll")]
  public static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);

  public const int SW_RESTORE = 9;
  public const uint SWP_NOZORDER = 0x0004;
  public const uint SWP_SHOWWINDOW = 0x0040;
  public const uint PW_RENDERFULLCONTENT = 0x00000002;
  public const uint MOUSEEVENTF_LEFTDOWN = 0x0002;
  public const uint MOUSEEVENTF_LEFTUP = 0x0004;

  public static void ClickAt(int x, int y) {
    SetCursorPos(x, y);
    System.Threading.Thread.Sleep(120);
    mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, UIntPtr.Zero);
    System.Threading.Thread.Sleep(60);
    mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, UIntPtr.Zero);
  }
}
"@
}

function Save-WindowScreenshot([IntPtr]$hwnd, [int]$width, [int]$height, [string]$filePath) {
  [void][Win32Shot]::ShowWindow($hwnd, [Win32Shot]::SW_RESTORE)
  [void][Win32Shot]::SetWindowPos($hwnd, [IntPtr]::Zero, 0, 0, $width, $height, ([Win32Shot]::SWP_NOZORDER -bor [Win32Shot]::SWP_SHOWWINDOW))
  [void][Win32Shot]::SetForegroundWindow($hwnd)
  Start-Sleep -Seconds 2

  $rect = New-Object Win32Shot+RECT
  $ok = [Win32Shot]::GetWindowRect($hwnd, [ref]$rect)
  if ($ok -and ($rect.Right - $rect.Left) -ge 200 -and ($rect.Bottom - $rect.Top) -ge 200) {
    $capX = [Math]::Max(0, $rect.Left)
    $capY = [Math]::Max(0, $rect.Top)
    $capW = $rect.Right - $capX
    $capH = $rect.Bottom - $capY
  } else {
    $vs = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $capX = $vs.Left
    $capY = $vs.Top
    $capW = [Math]::Min($vs.Width, $width)
    $capH = [Math]::Min($vs.Height, $height)
  }

  $bmp = New-Object System.Drawing.Bitmap $capW, $capH
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  try {
    $hdc = $g.GetHdc()
    $printed = $false
    try {
      # PrintWindow captures the 1C window itself even when cmd.exe sits on top
      $printed = [Win32Shot]::PrintWindow($hwnd, $hdc, [Win32Shot]::PW_RENDERFULLCONTENT)
    } finally {
      $g.ReleaseHdc($hdc)
    }
    if (-not $printed) {
      Write-Host "PrintWindow returned false; falling back to CopyFromScreen"
      $g.CopyFromScreen($capX, $capY, 0, 0, $bmp.Size)
    }
    $bmp.Save($filePath, [System.Drawing.Imaging.ImageFormat]::Png)
    $mode = if ($printed) { "PrintWindow" } else { "CopyFromScreen" }
    Write-Host "Saved screenshot: $filePath (${capW}x${capH}, $mode)"
  } finally {
    $g.Dispose()
    $bmp.Dispose()
  }
}

$logPath = Join-Path $OutDir "ui-capture.log"
$args1c = @(
  "ENTERPRISE",
  "/F", "`"$IbPath`"",
  "/DisableStartupDialogs",
  "/DisableStartupMessages",
  "/Out", "`"$logPath`""
)

Write-Host "Launching 1C client for form screenshots..."
$proc = Start-Process -FilePath $V8Exe -ArgumentList $args1c -PassThru
$null = $proc.Handle

try {
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $hwnd = [IntPtr]::Zero
  while ($sw.Elapsed.TotalSeconds -lt $StartupTimeoutSeconds) {
    if ($proc.HasExited) {
      throw "1cv8 exited prematurely (exit=$($proc.ExitCode))"
    }
    $proc.Refresh()
    if ($proc.MainWindowHandle -ne [IntPtr]::Zero -and -not [string]::IsNullOrWhiteSpace($proc.MainWindowTitle)) {
      $hwnd = $proc.MainWindowHandle
      Write-Host "Found 1C window: '$($proc.MainWindowTitle)' (handle=$hwnd)"
      break
    }
    Start-Sleep -Milliseconds 500
  }

  if ($hwnd -eq [IntPtr]::Zero) {
    throw "1C main window did not appear within ${StartupTimeoutSeconds}s (runner may be headless Session 0)"
  }

  Write-Host "Waiting ${RenderWaitSeconds}s for initial form render..."
  Start-Sleep -Seconds $RenderWaitSeconds

  foreach ($size in $Sizes) {
    $parts = $size -split "x"
    if ($parts.Count -ne 2) { continue }
    $w = [int]$parts[0]
    $h = [int]$parts[1]
    $pngPath = Join-Path $OutDir "form-$($w)x$($h).png"
    Save-WindowScreenshot -hwnd $hwnd -width $w -height $h -filePath $pngPath
  }

  if ($CaptureTabs) {
    $w = 1440; $h = 900
    [void][Win32Shot]::ShowWindow($hwnd, [Win32Shot]::SW_RESTORE)
    [void][Win32Shot]::SetWindowPos($hwnd, [IntPtr]::Zero, 0, 0, $w, $h, ([Win32Shot]::SWP_NOZORDER -bor [Win32Shot]::SWP_SHOWWINDOW))
    [void][Win32Shot]::SetForegroundWindow($hwnd)
    Start-Sleep -Seconds 1
    $rect = New-Object Win32Shot+RECT
    [void][Win32Shot]::GetWindowRect($hwnd, [ref]$rect)
    # Measured positions of native tab headers ("Старт", "Общие замеры", "Разбор", "Сравнение и эталоны") on 1440x900
    # First click after resize can be consumed by window focus, so click "start" twice.
    $tabs = @(
      @{ name = "start";   x = $rect.Left + 42;  y = $rect.Top + 286; doubleClick = $true },
      @{ name = "details"; x = $rect.Left + 215; y = $rect.Top + 286; doubleClick = $false },
      @{ name = "files";   x = $rect.Left + 315; y = $rect.Top + 286; doubleClick = $false }
    )
    foreach ($t in $tabs) {
      try {
        if ($t.doubleClick) {
          [Win32Shot]::ClickAt($t.x, $t.y)
          Start-Sleep -Milliseconds 400
        }
        [Win32Shot]::ClickAt($t.x, $t.y)
        Start-Sleep -Seconds 2
        $pngPath = Join-Path $OutDir "form-1440x900-$($t.name).png"
        Save-WindowScreenshot -hwnd $hwnd -width $w -height $h -filePath $pngPath
      } catch {
        Write-Host "Tab capture '$($t.name)' failed (non-fatal): $_"
      }
    }
  }
} finally {
  if (-not $proc.HasExited) {
    Write-Host "Closing 1C client..."
    [void]$proc.CloseMainWindow()
    if (-not $proc.WaitForExit(8000)) {
      Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    }
  }
}
