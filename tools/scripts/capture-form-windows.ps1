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

  [StructLayout(LayoutKind.Sequential)]
  public struct POINT {
    public int X;
    public int Y;
  }

  [DllImport("user32.dll")]
  public static extern IntPtr WindowFromPoint(POINT pt);

  [DllImport("user32.dll")]
  public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);

  [DllImport("user32.dll")]
  public static extern bool ScreenToClient(IntPtr hWnd, ref POINT lpPoint);

  [DllImport("user32.dll")]
  public static extern bool PostMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);

  [DllImport("user32.dll", CharSet = CharSet.Auto)]
  public static extern int GetClassName(IntPtr hWnd, System.Text.StringBuilder lpClassName, int nMaxCount);

  [DllImport("user32.dll")]
  public static extern bool BringWindowToTop(IntPtr hWnd);

  public static readonly IntPtr HWND_TOPMOST = new IntPtr(-1);
  public static readonly IntPtr HWND_NOTOPMOST = new IntPtr(-2);
  public const int SW_RESTORE = 9;
  public const uint SWP_NOZORDER = 0x0004;
  public const uint SWP_NOMOVE = 0x0002;
  public const uint SWP_NOSIZE = 0x0001;
  public const uint SWP_SHOWWINDOW = 0x0040;
  public const uint PW_RENDERFULLCONTENT = 0x00000002;
  public const uint MOUSEEVENTF_LEFTDOWN = 0x0002;
  public const uint MOUSEEVENTF_LEFTUP = 0x0004;
  public const uint WM_MOUSEMOVE = 0x0200;
  public const uint WM_LBUTTONDOWN = 0x0201;
  public const uint WM_LBUTTONUP = 0x0202;
  public const int MK_LBUTTON = 0x0001;

  public static bool IsPointOnPid(int x, int y, uint pid) {
    POINT pt = new POINT();
    pt.X = x;
    pt.Y = y;
    IntPtr hit = WindowFromPoint(pt);
    if (hit == IntPtr.Zero) return false;
    uint hitPid = 0;
    GetWindowThreadProcessId(hit, out hitPid);
    return hitPid == pid;
  }

  public static string PostClickAt(int x, int y) {
    POINT pt = new POINT();
    pt.X = x;
    pt.Y = y;
    IntPtr hit = WindowFromPoint(pt);
    if (hit == IntPtr.Zero) return "hit=0";
    POINT client = new POINT();
    client.X = x;
    client.Y = y;
    ScreenToClient(hit, ref client);
    IntPtr lParam = new IntPtr((client.Y << 16) | (client.X & 0xFFFF));
    System.Text.StringBuilder sb = new System.Text.StringBuilder(64);
    GetClassName(hit, sb, sb.Capacity);
    PostMessage(hit, WM_MOUSEMOVE, IntPtr.Zero, lParam);
    System.Threading.Thread.Sleep(40);
    PostMessage(hit, WM_LBUTTONDOWN, new IntPtr(MK_LBUTTON), lParam);
    System.Threading.Thread.Sleep(60);
    PostMessage(hit, WM_LBUTTONUP, IntPtr.Zero, lParam);
    return "hwnd=" + hit + " class=" + sb.ToString() + " client=(" + client.X + "," + client.Y + ")";
  }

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

# At both CI window sizes on Windows only the active tab interrupts the grey
# bottom rule at y=296. Compare a strip with the page below, away from text.
# A blinking caret elsewhere must never count as a successful tab switch.
function Test-ActiveTab([string]$path, [int]$expectedX) {
  $bitmap = [System.Drawing.Bitmap]::new($path)
  try {
    $selected = @()
    foreach ($x in @(43, 110, 227, 322)) {
      $matches = 0
      for ($dx = -8; $dx -le 8; $dx++) {
        $edge = $bitmap.GetPixel(($x + $dx), 296)
        $page = $bitmap.GetPixel(($x + $dx), 299)
        if ($page.R -ge 245 -and $edge.ToArgb() -eq $page.ToArgb()) { $matches++ }
      }
      if ($matches -ge 14) { $selected += $x }
    }
    Write-Host "Tab check: expected x=$expectedX, selected x=$selected"
    return ($selected.Count -eq 1 -and $selected[0] -eq $expectedX)
  } finally {
    $bitmap.Dispose()
  }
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
    [void][Win32Shot]::SetWindowPos($hwnd, [Win32Shot]::HWND_TOPMOST, 0, 0, $w, $h, [Win32Shot]::SWP_SHOWWINDOW)
    [void][Win32Shot]::BringWindowToTop($hwnd)
    [void][Win32Shot]::SetForegroundWindow($hwnd)
    Start-Sleep -Seconds 2
    $rect = New-Object Win32Shot+RECT
    [void][Win32Shot]::GetWindowRect($hwnd, [ref]$rect)
    Write-Host "1C window rect for tabs: ($($rect.Left),$($rect.Top))..($($rect.Right),$($rect.Bottom))"
    $targetPid = [uint32]$proc.Id

    # Track hashes so we never silently publish a duplicate of another tab.
    $seenHashes = @{}
    $overviewPng = Join-Path $OutDir "form-1440x900.png"
    if (Test-Path $overviewPng) {
      $overviewHash = (Get-FileHash -Path $overviewPng -Algorithm SHA256).Hash
      $seenHashes[$overviewHash] = "overview"
      Write-Host "Baseline overview hash: $($overviewHash.Substring(0, 12))"
    }

    # Exact measured midpoints of tab headers on 1440x900.
    # Capture "start" last so the window is already focused and settled from prior clicks.
    $tabs = @(
      @{ name = "details"; x = $rect.Left + 227; y = $rect.Top + 283 },
      @{ name = "files";   x = $rect.Left + 322; y = $rect.Top + 283 },
      @{ name = "start";   x = $rect.Left + 43;  y = $rect.Top + 283 }
    )
    try {
      foreach ($t in $tabs) {
        try {
          $pngPath = Join-Path $OutDir "form-1440x900-$($t.name).png"
          $maxAttempts = 3
          $capturedUnique = $false
          for ($attempt = 1; $attempt -le $maxAttempts; $attempt++) {
            [void][Win32Shot]::SetWindowPos($hwnd, [Win32Shot]::HWND_TOPMOST, 0, 0, $w, $h, [Win32Shot]::SWP_SHOWWINDOW)
            [void][Win32Shot]::BringWindowToTop($hwnd)
            [void][Win32Shot]::SetForegroundWindow($hwnd)
            $cy = if ($attempt -eq 3) { $t.y - 2 } else { $t.y }
            $on1c = [Win32Shot]::IsPointOnPid($t.x, $cy, $targetPid)
            if (-not $on1c) { continue }
            if ($attempt -eq 1) {
              $info = [Win32Shot]::PostClickAt($t.x, $cy)
              Write-Host "Tab '$($t.name)' attempt $attempt PostMessage ($($t.x),$cy) $info"
            } elseif ($attempt -eq 2) {
              Write-Host "Tab '$($t.name)' attempt $attempt mouse_event ($($t.x),$cy) on1C=$on1c"
              [Win32Shot]::ClickAt($t.x, $cy)
            } else {
              $info = [Win32Shot]::PostClickAt($t.x, $cy)
              Write-Host "Tab '$($t.name)' attempt $attempt PostMessage+Click ($($t.x),$cy) $info"
              Start-Sleep -Milliseconds 300
              [Win32Shot]::ClickAt($t.x, $cy)
            }
            Start-Sleep -Seconds 2
            Save-WindowScreenshot -hwnd $hwnd -width $w -height $h -filePath $pngPath
            if (-not (Test-ActiveTab $pngPath ($t.x - $rect.Left))) {
              Write-Host "Tab '$($t.name)' not active on attempt $attempt; retrying"
              Remove-Item -LiteralPath $pngPath -Force
              continue
            }
            $hash = (Get-FileHash -Path $pngPath -Algorithm SHA256).Hash
            if (-not $seenHashes.ContainsKey($hash)) {
              $seenHashes[$hash] = $t.name
              Write-Host "Verified unique tab '$($t.name)' on attempt $attempt (hash=$($hash.Substring(0, 12)))"
              $capturedUnique = $true
              break
            }
            $dupOf = $seenHashes[$hash]
            Write-Host "Attempt $attempt for tab '$($t.name)' matched '$dupOf' (hash=$($hash.Substring(0, 12))); retrying..."
            Start-Sleep -Seconds 1
          }
          if (-not $capturedUnique) {
            Write-Host "WARNING: no verified screenshot for tab '$($t.name)' after $maxAttempts attempts"
            Remove-Item -Path $pngPath -Force -ErrorAction SilentlyContinue
          }
          # Resize only after verifying Start. No extra click or new client.
          if ($capturedUnique -and $t.name -eq "start" -and $Sizes -contains "1280x720") {
            $smallPath = Join-Path $OutDir "form-1280x720-start.png"
            Save-WindowScreenshot -hwnd $hwnd -width 1280 -height 720 -filePath $smallPath
            if (-not (Test-ActiveTab $smallPath ($t.x - $rect.Left))) {
              Write-Warning "Start tab lost after resize to 1280x720"
              Remove-Item -LiteralPath $smallPath -Force
            }
          }
        } catch {
          Write-Host "Tab capture '$($t.name)' failed (non-fatal): $_"
        }
      }
    } finally {
      [void][Win32Shot]::SetWindowPos($hwnd, [Win32Shot]::HWND_NOTOPMOST, 0, 0, 0, 0, ([Win32Shot]::SWP_NOMOVE -bor [Win32Shot]::SWP_NOSIZE -bor [Win32Shot]::SWP_SHOWWINDOW))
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
