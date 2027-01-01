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
  [int]$RenderWaitSeconds = 1,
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

  [DllImport("user32.dll", SetLastError = true)]
  public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr dpiContext);

  public static IntPtr EnterPhysicalDpiContext() {
    // DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE
    IntPtr previous = SetThreadDpiAwarenessContext(new IntPtr(-3));
    if (previous == IntPtr.Zero) throw new System.ComponentModel.Win32Exception();
    return previous;
  }

  public static RECT GetPhysicalWindowRect(IntPtr hWnd) {
    IntPtr previous = EnterPhysicalDpiContext();
    try {
      RECT rect;
      if (!GetWindowRect(hWnd, out rect)) throw new InvalidOperationException("Cannot read physical window bounds");
      return rect;
    } finally {
      SetThreadDpiAwarenessContext(previous);
    }
  }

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
  public const uint MOUSEEVENTF_WHEEL = 0x0800;
  public const uint WM_MOUSEMOVE = 0x0200;
  public const uint WM_LBUTTONDOWN = 0x0201;
  public const uint WM_LBUTTONUP = 0x0202;
  public const uint WM_MOUSEWHEEL = 0x020A;
  public const int MK_LBUTTON = 0x0001;

  public static void ScrollUpAt(int x, int y, int ticks) {
    ScrollAt(x, y, ticks, 360);
  }

  public static void ScrollDownAt(int x, int y, int ticks) {
    ScrollAt(x, y, ticks, -360);
  }

  private static void ScrollAt(int x, int y, int ticks, int delta) {
    SetCursorPos(x, y);
    System.Threading.Thread.Sleep(120);
    POINT pt = new POINT();
    pt.X = x;
    pt.Y = y;
    IntPtr hit = WindowFromPoint(pt);
    IntPtr lParam = new IntPtr((y << 16) | (x & 0xFFFF));
    IntPtr wParam = new IntPtr(unchecked(delta << 16));
    uint mouseDelta = unchecked((uint)delta);
    for (int i = 0; i < ticks; i++) {
      if (hit != IntPtr.Zero) {
        PostMessage(hit, WM_MOUSEWHEEL, wParam, lParam);
      }
      mouse_event(MOUSEEVENTF_WHEEL, 0, 0, mouseDelta, UIntPtr.Zero);
      System.Threading.Thread.Sleep(40);
    }
  }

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

  public static string GetPointWindowInfo(int x, int y) {
    POINT pt = new POINT();
    pt.X = x;
    pt.Y = y;
    IntPtr hit = WindowFromPoint(pt);
    if (hit == IntPtr.Zero) return "hit=0";
    uint hitPid = 0;
    GetWindowThreadProcessId(hit, out hitPid);
    System.Text.StringBuilder sb = new System.Text.StringBuilder(64);
    GetClassName(hit, sb, sb.Capacity);
    return "hwnd=" + hit + " pid=" + hitPid + " class=" + sb.ToString();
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

function Find-TabDividers($bitmap, [int]$yTop, [int]$yBot) {
  if ($yTop -lt 0 -or $yBot -ge $bitmap.Height -or $yBot -le $yTop) { return @() }
  $rawDivs = @()
  $minHits = [Math]::Max(8, [int](($yBot - $yTop) * 0.7))
  for ($x = 8; $x -lt [Math]::Min(650, $bitmap.Width - 20); $x++) {
    $hits = 0
    for ($yy = $yTop; $yy -le $yBot; $yy++) {
      $c = $bitmap.GetPixel($x, $yy)
      if ($c.R -ge 140 -and $c.R -le 220 -and [Math]::Abs($c.R - $c.G) -le 12 -and [Math]::Abs($c.R - $c.B) -le 12) {
        $hits++
      }
    }
    if ($hits -ge $minHits) { $rawDivs += $x }
  }
  $divs = @()
  foreach ($dx in $rawDivs) {
    if ($divs.Count -eq 0 -or ($dx - $divs[$divs.Count - 1]) -gt 12) {
      $divs += $dx
    }
  }
  return $divs
}

function Find-ActiveTabCenters($bitmap, [int]$yEdge, [int]$yPage, $centers) {
  $selected = @()
  foreach ($x in $centers) {
    $matches = 0
    for ($dx = -8; $dx -le 8; $dx++) {
      $px = [Math]::Max(0, [Math]::Min($bitmap.Width - 1, $x + $dx))
      $edge = $bitmap.GetPixel($px, $yEdge)
      $page = $bitmap.GetPixel($px, $yPage)
      if ($page.R -ge 240 -and [Math]::Abs($edge.R - $page.R) -le 6 -and [Math]::Abs($edge.G - $page.G) -le 6 -and [Math]::Abs($edge.B - $page.B) -le 6) {
        $matches++
      }
    }
    if ($matches -ge 14) { $selected += $x }
  }
  return $selected
}

function Test-GreyHorizontalRule($bitmap, [int]$y, [int]$scanLeft, [int]$scanRight) {
  $grey = 0
  for ($x = $scanLeft; $x -lt $scanRight; $x += 2) {
    $c = $bitmap.GetPixel($x, $y)
    if ($c.R -ge 140 -and $c.R -le 225 -and [Math]::Abs($c.R - $c.G) -le 12 -and [Math]::Abs($c.R - $c.B) -le 12) {
      $grey++
    }
  }
  return ($grey -ge (($scanRight - $scanLeft) / 2 * 0.85))
}

# Dynamically locate either TabsOnBottom (current layout) or TabsOnTop (legacy)
# border and tab midpoints, requiring one active tab to interrupt the rule so
# table headers and card borders never produce false positives.
function Get-TabStripGeometry([string]$path) {
  $bitmap = [System.Drawing.Bitmap]::new($path)
  try {
    $scanRight = [Math]::Min(1150, $bitmap.Width - 40)
    $scanLeft = [Math]::Min(500, [Math]::Max(50, [int]($bitmap.Width * 0.45)))
    if (($scanRight - $scanLeft) -ge 100) {
      # 1) TabsOnBottom: scan bottom-up, dividers below the rule, page above.
      $bottomStart = $bitmap.Height - 18
      $bottomEnd = [Math]::Max(200, [int]($bitmap.Height * 0.45))
      for ($y = $bottomStart; $y -ge $bottomEnd; $y--) {
        if (-not (Test-GreyHorizontalRule $bitmap $y $scanLeft $scanRight)) { continue }
        $divs = Find-TabDividers $bitmap ($y + 2) ([Math]::Min($bitmap.Height - 1, $y + 18))
        if ($divs.Count -ge 3 -and $divs[0] -le 60) {
          $centers = @()
          for ($i = 0; $i -lt [Math]::Min(3, $divs.Count - 1); $i++) {
            $centers += [int](($divs[$i] + $divs[$i + 1]) / 2)
          }
          $yPage = [Math]::Max(0, $y - 3)
          $selected = Find-ActiveTabCenters $bitmap $y $yPage $centers
          if ($selected.Count -eq 1) {
            return @{ position = "bottom"; yEdge = $y; yClick = [Math]::Min($bitmap.Height - 1, $y + 13); yPage = $yPage; centers = $centers }
          }
        }
      }
      # 2) TabsOnTop fallback: dividers above the rule, page below.
      for ($y = 200; $y -lt [Math]::Min(520, $bitmap.Height - 20); $y++) {
        if (-not (Test-GreyHorizontalRule $bitmap $y $scanLeft $scanRight)) { continue }
        $divs = Find-TabDividers $bitmap ([Math]::Max(0, $y - 18)) ([Math]::Max(1, $y - 2))
        if ($divs.Count -ge 3 -and $divs[0] -le 60) {
          $centers = @()
          for ($i = 0; $i -lt [Math]::Min(3, $divs.Count - 1); $i++) {
            $centers += [int](($divs[$i] + $divs[$i + 1]) / 2)
          }
          $yPage = [Math]::Min($bitmap.Height - 1, $y + 3)
          $selected = Find-ActiveTabCenters $bitmap $y $yPage $centers
          if ($selected.Count -eq 1) {
            return @{ position = "top"; yEdge = $y; yClick = [Math]::Max(0, $y - 13); yPage = $yPage; centers = $centers }
          }
        }
      }
    }
    return $null
  } finally {
    $bitmap.Dispose()
  }
}

# Only the active tab interrupts the grey border rule of the tab strip.
# Compare a strip along yEdge with the page background 3px inside the page.
function Test-ActiveTab([string]$path, [int]$expectedX, $cachedGeom = $null) {
  $geom = if ($null -ne $cachedGeom) { $cachedGeom } else { Get-TabStripGeometry $path }
  if ($null -eq $geom) {
    Write-Host "Tab check: no visible tab strip found in $path"
    return $false
  }
  $yEdge = $geom.yEdge
  $yPage = if ($geom.ContainsKey("yPage")) { $geom.yPage } else { $yEdge + 3 }
  $centers = $geom.centers
  $bitmap = [System.Drawing.Bitmap]::new($path)
  try {
    $selected = Find-ActiveTabCenters $bitmap $yEdge $yPage $centers
    Write-Host "Tab check ($($geom.position)): yEdge=$yEdge yPage=$yPage centers=($($centers -join ',')) expected x=$expectedX, selected x=$($selected -join ' ')"
    return ($selected.Count -eq 1 -and [Math]::Abs($selected[0] - $expectedX) -le 10)
  } finally {
    $bitmap.Dispose()
  }
}

function Save-WindowScreenshot([IntPtr]$hwnd, [int]$width, [int]$height, [string]$filePath) {
  [void][Win32Shot]::ShowWindow($hwnd, [Win32Shot]::SW_RESTORE)
  [void][Win32Shot]::SetWindowPos($hwnd, [IntPtr]::Zero, 0, 0, $width, $height, ([Win32Shot]::SWP_NOZORDER -bor [Win32Shot]::SWP_SHOWWINDOW))
  [void][Win32Shot]::SetForegroundWindow($hwnd)
  Start-Sleep -Milliseconds 120

  # PrintWindow renders in physical pixels, even if the caller uses logical coordinates.
  $rect = [Win32Shot]::GetPhysicalWindowRect($hwnd)
  $capW = $rect.Right - $rect.Left
  $capH = $rect.Bottom - $rect.Top
  if ($capW -lt 200 -or $capH -lt 200) { throw "Invalid 1C window size: ${capW}x${capH}" }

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
      $previousDpiContext = [Win32Shot]::EnterPhysicalDpiContext()
      try {
        $screen = [System.Windows.Forms.Screen]::FromHandle($hwnd).Bounds
        $bounds = [System.Drawing.Rectangle]::new($rect.Left, $rect.Top, $capW, $capH)
        if (-not $screen.Contains($bounds)) {
          throw "PrintWindow failed and the physical window does not fit on screen: $bounds"
        }
        $g.CopyFromScreen($rect.Left, $rect.Top, 0, 0, $bmp.Size)
      } finally {
        [void][Win32Shot]::SetThreadDpiAwarenessContext($previousDpiContext)
      }
    }
    $bmp.Save($filePath, [System.Drawing.Imaging.ImageFormat]::Png)
    $mode = if ($printed) { "PrintWindow" } else { "CopyFromScreen" }
    Write-Host "Captured ${capW}x${capH} physical pixels ($mode)"
  } finally {
    $g.Dispose()
    $bmp.Dispose()
  }
}

# Detect and verify tabs on the native bitmap before resizing it for publication.
function Publish-WindowScreenshot([string]$source, [string]$destination, [int]$width, [int]$height) {
  $bitmap = [System.Drawing.Bitmap]::new($source)
  try {
    if ($bitmap.Width -eq $width -and $bitmap.Height -eq $height) {
      Copy-Item -LiteralPath $source -Destination $destination -Force
    } else {
      $output = [System.Drawing.Bitmap]::new($width, $height)
      try {
        $graphics = [System.Drawing.Graphics]::FromImage($output)
        try {
          $graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
          $graphics.DrawImage($bitmap, 0, 0, $width, $height)
        } finally {
          $graphics.Dispose()
        }
        $output.Save($destination, [System.Drawing.Imaging.ImageFormat]::Png)
      } finally {
        $output.Dispose()
      }
    }
    Write-Host "Saved screenshot: $destination (${width}x${height}, from $($bitmap.Width)x$($bitmap.Height))"
  } finally {
    $bitmap.Dispose()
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

$rawDir = Join-Path ([System.IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString())
try {
  New-Item -ItemType Directory -Path $rawDir | Out-Null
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
    Start-Sleep -Milliseconds 150
  }

  if ($hwnd -eq [IntPtr]::Zero) {
    throw "1C main window did not appear within ${StartupTimeoutSeconds}s (runner may be headless Session 0)"
  }

  Write-Host "Waiting ${RenderWaitSeconds}s for initial form render..."
  Start-Sleep -Seconds $RenderWaitSeconds

  if (-not $CaptureTabs) {
    foreach ($size in $Sizes) {
      $parts = $size -split "x"
      if ($parts.Count -ne 2) { continue }
      $w = [int]$parts[0]
      $h = [int]$parts[1]
      $name = "form-$($w)x$($h).png"
      $pngPath = Join-Path $rawDir $name
      Save-WindowScreenshot -hwnd $hwnd -width $w -height $h -filePath $pngPath
      Publish-WindowScreenshot $pngPath (Join-Path $OutDir $name) $w $h
    }
  }

  if ($CaptureTabs) {
    $w = 1440; $h = 900
    [void][Win32Shot]::ShowWindow($hwnd, [Win32Shot]::SW_RESTORE)
    [void][Win32Shot]::SetWindowPos($hwnd, [Win32Shot]::HWND_TOPMOST, 0, 0, $w, $h, [Win32Shot]::SWP_SHOWWINDOW)
    [void][Win32Shot]::BringWindowToTop($hwnd)
    [void][Win32Shot]::SetForegroundWindow($hwnd)
    Start-Sleep -Milliseconds 120
    $rect = New-Object Win32Shot+RECT
    if (-not [Win32Shot]::GetWindowRect($hwnd, [ref]$rect)) {
      throw "Cannot read 1C window bounds for tab clicks"
    }
    Write-Host "1C window rect for tabs: ($($rect.Left),$($rect.Top))..($($rect.Right),$($rect.Bottom))"
    $targetPid = [uint32]$proc.Id

    # Scroll over the outer form left margin so wheel events never hit an embedded HTML iframe.
    $scrollX = $rect.Left + 10
    $scrollY = $rect.Top + [Math]::Min(450, [int]($h * 0.5))
    Write-Host "Scrolling outer form to top at ($scrollX,$scrollY)..."
    [Win32Shot]::ScrollUpAt($scrollX, $scrollY, 6)
    Start-Sleep -Milliseconds 120

    # Track hashes so we never silently publish a duplicate of another tab.
    $seenHashes = @{}
    $overviewPng = Join-Path $rawDir "form-1440x900.png"
    Save-WindowScreenshot -hwnd $hwnd -width $w -height $h -filePath $overviewPng
    if (-not [Win32Shot]::GetWindowRect($hwnd, [ref]$rect) -or
        $rect.Right -le $rect.Left -or $rect.Bottom -le $rect.Top) {
      throw "Invalid 1C logical window bounds for tab clicks"
    }
    $physicalRect = [Win32Shot]::GetPhysicalWindowRect($hwnd)
    $scaleX = ($physicalRect.Right - $physicalRect.Left) / ($rect.Right - $rect.Left)
    $scaleY = ($physicalRect.Bottom - $physicalRect.Top) / ($rect.Bottom - $rect.Top)
    Write-Host "Window scale (physical/logical): x=$scaleX y=$scaleY"
    $overviewLogicalPng = Join-Path $OutDir "form-1440x900.png"
    Publish-WindowScreenshot $overviewPng $overviewLogicalPng $w $h
    if (Test-Path $overviewLogicalPng) {
      $overviewHash = (Get-FileHash -Path $overviewLogicalPng -Algorithm SHA256).Hash
      $seenHashes[$overviewHash] = "overview"
      Write-Host "Baseline overview hash: $($overviewHash.Substring(0, 12))"
    }

    # Auto-detect exact midpoints of tab headers on the normalized logical 1440x900 PNG
    # so detection and verification stay independent of monitor DPI scaling (100/125/150/200%).
    $scrollForTabs = $false
    $geom = if (Test-Path $overviewLogicalPng) { Get-TabStripGeometry $overviewLogicalPng } else { $null }
    if ($null -eq $geom) {
      # Fresh CI infobase expands the onboarding panel above TabsOnBottom, pushing the strip below y=900.
      Write-Host "Tab strip not visible on top 1440x900 capture; scrolling outer form down at ($scrollX,$scrollY)..."
      [Win32Shot]::ScrollDownAt($scrollX, $scrollY, 12)
      Start-Sleep -Milliseconds 150
      $probeRaw = Join-Path $rawDir "tab-probe-1440x900.png"
      $probeLogical = Join-Path $rawDir "tab-probe-1440x900-logical.png"
      Save-WindowScreenshot -hwnd $hwnd -width $w -height $h -filePath $probeRaw
      Publish-WindowScreenshot $probeRaw $probeLogical $w $h
      $geom = Get-TabStripGeometry $probeLogical
      if ($null -ne $geom) {
        $scrollForTabs = $true
        Write-Host "Detected tab strip after scrolling down ($($geom.position)): yEdge=$($geom.yEdge) yClick=$($geom.yClick) centers=($($geom.centers -join ','))"
      }
      [Win32Shot]::ScrollUpAt($scrollX, $scrollY, 16)
      Start-Sleep -Milliseconds 120
    }
    if ($null -eq $geom) {
      Write-Host "WARNING: no visible TabsOnBottom or TabsOnTop strip detected even after scrolling"
      return
    }
    Write-Host "Detected logical tab geometry ($($geom.position)): yEdge=$($geom.yEdge) yClick=$($geom.yClick) centers=($($geom.centers -join ','))"
    $tabs = @(
      @{ name = "start"; x = $rect.Left + $geom.centers[0]; y = $rect.Top + $geom.yClick },
      @{ name = "measurements"; x = $rect.Left + $geom.centers[1]; y = $rect.Top + $geom.yClick }
    )
    if ($geom.centers.Count -ge 3) {
      $tabs += @{ name = "files"; x = $rect.Left + $geom.centers[2]; y = $rect.Top + $geom.yClick }
    }
    try {
      foreach ($t in $tabs) {
        try {
          $name = "form-1440x900-$($t.name).png"
          $pngPath = Join-Path $rawDir $name
          $pubPath = Join-Path $OutDir $name
          $verifyPath = Join-Path $rawDir "verify-$name"
          Remove-Item -LiteralPath $pubPath -Force -ErrorAction SilentlyContinue
          Remove-Item -LiteralPath $verifyPath -Force -ErrorAction SilentlyContinue
          $maxAttempts = 3
          $capturedUnique = $false
          for ($attempt = 1; $attempt -le $maxAttempts; $attempt++) {
            [void][Win32Shot]::SetWindowPos($hwnd, [Win32Shot]::HWND_TOPMOST, 0, 0, $w, $h, [Win32Shot]::SWP_SHOWWINDOW)
            [void][Win32Shot]::BringWindowToTop($hwnd)
            [void][Win32Shot]::SetForegroundWindow($hwnd)
            if ($scrollForTabs) {
              [Win32Shot]::ScrollDownAt($scrollX, $scrollY, 12)
              Start-Sleep -Milliseconds 120
            }
            $cy = if ($attempt -eq 3) { $t.y - 2 } else { $t.y }
            $clickX = [int]$t.x
            $clickY = [int]$cy
            $on1c = [Win32Shot]::IsPointOnPid($clickX, $clickY, $targetPid)
            if (-not $on1c) {
              $hitInfo = [Win32Shot]::GetPointWindowInfo($clickX, $clickY)
              Write-Host "Tab '$($t.name)' attempt $attempt skipped: ($clickX,$clickY) covered by [$hitInfo] (expected pid=$targetPid)"
              Start-Sleep -Milliseconds 300
              continue
            }
            if ($attempt -eq 1) {
              $info = [Win32Shot]::PostClickAt($clickX, $clickY)
              Write-Host "Tab '$($t.name)' attempt $attempt PostMessage ($clickX,$clickY) [logical, scale=$scaleX,$scaleY] $info"
            } elseif ($attempt -eq 2) {
              Write-Host "Tab '$($t.name)' attempt $attempt mouse_event ($clickX,$clickY) [logical, scale=$scaleX,$scaleY] on1C=$on1c"
              [Win32Shot]::ClickAt($clickX, $clickY)
            } else {
              $info = [Win32Shot]::PostClickAt($clickX, $clickY)
              Write-Host "Tab '$($t.name)' attempt $attempt PostMessage+Click ($clickX,$clickY) [logical, scale=$scaleX,$scaleY] $info"
              Start-Sleep -Milliseconds 300
              [Win32Shot]::ClickAt($clickX, $clickY)
            }
            Start-Sleep -Milliseconds 200
            Save-WindowScreenshot -hwnd $hwnd -width $w -height $h -filePath $pngPath
            Publish-WindowScreenshot $pngPath $verifyPath $w $h
            if (-not (Test-ActiveTab $verifyPath ($t.x - $rect.Left) $geom)) {
              Write-Host "Tab '$($t.name)' not active on attempt $attempt; retrying"
              Remove-Item -LiteralPath $pngPath -Force -ErrorAction SilentlyContinue
              Remove-Item -LiteralPath $verifyPath -Force -ErrorAction SilentlyContinue
              continue
            }
            $publishSrc = $verifyPath
            if ($scrollForTabs) {
              [Win32Shot]::ScrollUpAt($scrollX, $scrollY, 16)
              Start-Sleep -Milliseconds 120
              $topRaw = Join-Path $rawDir "top-$name"
              $topLogical = Join-Path $rawDir "top-logical-$name"
              Save-WindowScreenshot -hwnd $hwnd -width $w -height $h -filePath $topRaw
              Publish-WindowScreenshot $topRaw $topLogical $w $h
              $publishSrc = $topLogical
            }
            $hash = (Get-FileHash -Path $publishSrc -Algorithm SHA256).Hash
            if (-not $seenHashes.ContainsKey($hash) -or
                ($t.name -in @("start", "measurements") -and $seenHashes[$hash] -eq "overview")) {
              $seenHashes[$hash] = $t.name
              Write-Host "Verified unique tab '$($t.name)' on attempt $attempt (hash=$($hash.Substring(0, 12)))"
              Copy-Item -LiteralPath $publishSrc -Destination $pubPath -Force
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
          $smallName = $null
          if ($t.name -in @("start", "measurements") -and $Sizes -contains "1280x720") {
            $smallName = "form-1280x720-$($t.name).png"
            Remove-Item -LiteralPath (Join-Path $OutDir $smallName) -Force -ErrorAction SilentlyContinue
          }
          # Resize only after verifying the active tab. No extra click or new client.
          if ($capturedUnique -and $smallName) {
            $smallPath = Join-Path $rawDir $smallName
            $smallVerifyPath = Join-Path $rawDir "verify-$smallName"
            Save-WindowScreenshot -hwnd $hwnd -width 1280 -height 720 -filePath $smallPath
            Publish-WindowScreenshot $smallPath $smallVerifyPath 1280 720
            $smallGeom = Get-TabStripGeometry $smallVerifyPath
            if ($null -eq $smallGeom) {
              Write-Host "Tab strip below 1280x720 viewport; keeping screenshot captured right after verified 1440x900 tab '$($t.name)'"
              Copy-Item -LiteralPath $smallVerifyPath -Destination (Join-Path $OutDir $smallName) -Force
            } elseif (-not (Test-ActiveTab $smallVerifyPath ($t.x - $rect.Left) $smallGeom)) {
              Write-Warning "Tab '$($t.name)' lost after resize to 1280x720"
              Remove-Item -LiteralPath $smallPath -Force -ErrorAction SilentlyContinue
              Remove-Item -LiteralPath $smallVerifyPath -Force -ErrorAction SilentlyContinue
            } else {
              Copy-Item -LiteralPath $smallVerifyPath -Destination (Join-Path $OutDir $smallName) -Force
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
  if (Test-Path -LiteralPath $rawDir) {
    Remove-Item -LiteralPath $rawDir -Recurse -Force -ErrorAction SilentlyContinue
  }
  if (-not $proc.HasExited) {
    Write-Host "Closing 1C client..."
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
  }
}
