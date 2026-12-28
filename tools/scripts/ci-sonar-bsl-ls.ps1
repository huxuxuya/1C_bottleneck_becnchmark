param(
  [string]$DiffMode = "full"
)

$ErrorActionPreference = 'Stop'

New-Item -ItemType Directory -Force -Path "build\sonar", "C:\ci-cache\deps", "C:\ci-cache\sonar" | Out-Null
Remove-Item -Force -ErrorAction SilentlyContinue "build\sonar\bsl-json.json"
$ver = "1.0.7"
$jarPath = "C:\ci-cache\deps\bsl-language-server-$ver-exec.jar"
if (-not (Test-Path $jarPath)) {
  $url = "https://github.com/1c-syntax/bsl-language-server/releases/download/v$ver/bsl-language-server-$ver-exec.jar"
  Write-Host "Downloading $url ..."
  Invoke-WebRequest -Uri $url -OutFile "$jarPath.tmp"
  Move-Item "$jarPath.tmp" $jarPath
}

$isDiffMode = ($DiffMode -eq "diff")
$srcDir = "$PWD\edt\benchmark\src"
$srcTree = (git rev-parse HEAD:edt/benchmark/src).Trim()
$cfgHash = (Get-FileHash -LiteralPath ".bsl-language-server.json" -Algorithm SHA256).Hash.Substring(0, 12).ToLower()
$bslCacheKey = "$srcTree-$cfgHash-$ver"
$bslCacheFile = "C:\ci-cache\sonar\bsl-json-$bslCacheKey.json"

if (Test-Path $bslCacheFile) {
  Copy-Item $bslCacheFile "build\sonar\bsl-json.json" -Force
  Write-Host "BSL LS cache hit: $bslCacheFile"
  return
}

if ($isDiffMode -and (Test-Path "build\sonar\changed-bsl.txt")) {
  $diffFiles = @()
  $diffSrc = Join-Path $PWD "build\sonar\bsl-diff-src"
  if (Test-Path $diffSrc) { Remove-Item $diffSrc -Recurse -Force }
  New-Item -ItemType Directory -Force -Path $diffSrc | Out-Null
  $copied = 0
  foreach ($rel in (Get-Content "build\sonar\changed-bsl.txt" -Encoding UTF8)) {
    $relTrim = $rel.Trim()
    if ($relTrim -like "edt/benchmark/src/*" -and (Test-Path -LiteralPath $relTrim)) {
      $fullSrc = (Resolve-Path -LiteralPath $relTrim).Path
      $diffFiles += $fullSrc
      $sub = $relTrim.Substring("edt/benchmark/src/".Length)
      $dst = Join-Path $diffSrc ($sub -replace '/', '\')
      New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
      Copy-Item -LiteralPath $relTrim -Destination $dst -Force
      $copied++
    }
  }
  if ($copied -gt 0 -and $env:CI_BSL_LS_DAEMON_URL) {
    try {
      $daemonBase = $env:CI_BSL_LS_DAEMON_URL.TrimEnd('/')
      $health = Invoke-RestMethod -Uri "$daemonBase/health" -TimeoutSec 1 -ErrorAction Stop
      if ($health.ready) {
        $payload = @{
          files     = $diffFiles
          cfg_path  = (Join-Path $PWD ".bsl-language-server.json")
          timeout_s = 30
        } | ConvertTo-Json -Depth 3
        $headers = @{ "Content-Type" = "application/json; charset=utf-8" }
        if ($env:CI_BSL_LS_DAEMON_TOKEN) { $headers["X-CI-Token"] = $env:CI_BSL_LS_DAEMON_TOKEN }
        $resp = Invoke-RestMethod -Method Post -Uri "$daemonBase/analyze" -Headers $headers -Body ([Text.Encoding]::UTF8.GetBytes($payload)) -TimeoutSec 90 -ErrorAction Stop
        if ($resp.ok -and $resp.report) {
          $jsonText = $resp.report | ConvertTo-Json -Depth 12
          [System.IO.File]::WriteAllText((Join-Path $PWD "build\sonar\bsl-json.json"), $jsonText, [System.Text.UTF8Encoding]::new($false))
          Write-Host "[daemon] Warm BSL LS analyzed $($resp.files) file(s) in $($resp.elapsed_s)s"
          return
        }
      }
    } catch {
      Write-Host "[daemon] Warm BSL LS unavailable or failed ($_); falling back to CLI JAR."
    }
  }
  if ($copied -gt 0) {
    $srcDir = $diffSrc
    Write-Host "Fast PR BSL LS mode: scanning only $copied changed file(s)"
  }
}

$javaCmd = Get-Command java -ErrorAction SilentlyContinue
if ($javaCmd) {
  $javaExe = $javaCmd.Source
} else {
  $axiom = Get-ChildItem "C:\Program Files\Axiom", "C:\Program Files\1C\1CE\components" -Recurse -Filter "java.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($axiom) { $javaExe = $axiom.FullName } else { $javaExe = $null }
}

$sw = [Diagnostics.Stopwatch]::StartNew()
if ($javaExe) {
  $jsaPath = "C:\ci-cache\deps\bsl-ls-$ver-full.jsa"
  $jsaTmp = "$jsaPath.tmp"
  $javaArgs = @()
  $buildingCds = $false
  if (Test-Path $jsaPath) {
    $javaArgs += "-XX:SharedArchiveFile=$jsaPath"
    Write-Host "Using native BSL LS with CDS archive: $jsaPath"
  } else {
    if (Test-Path $jsaTmp) { Remove-Item $jsaTmp -Force -ErrorAction SilentlyContinue }
    $javaArgs += "-XX:ArchiveClassesAtExit=$jsaTmp"
    $buildingCds = $true
    Write-Host "Using native BSL LS (generating CDS archive -> $jsaPath): $javaExe"
  }
  $javaArgs += @(
    "-XX:+UseParallelGC",
    "-XX:TieredStopAtLevel=1",
    "-Dfile.encoding=UTF-8",
    "-Dsun.jnu.encoding=UTF-8",
    "--enable-native-access=ALL-UNNAMED",
    "-jar", $jarPath,
    "-a", "-s", $srcDir,
    "-o", "$PWD\build\sonar",
    "-r", "json",
    "-c", "$PWD\.bsl-language-server.json"
  )
  & $javaExe @javaArgs
  if ($LASTEXITCODE -ne 0) {
    if ($buildingCds -and (Test-Path $jsaTmp)) { Remove-Item $jsaTmp -Force -ErrorAction SilentlyContinue }
    throw "Native BSL Language Server failed with exit code $LASTEXITCODE"
  }
  if ($buildingCds -and (Test-Path $jsaTmp)) {
    Move-Item $jsaTmp $jsaPath -Force
    Write-Host "Generated CDS archive: $jsaPath"
  }
} else {
  Write-Host "Native java not found - falling back to Docker"
  $work = ($PWD.Path -replace '\\', '/')
  docker run --rm `
    -e LANG=C.UTF-8 `
    -e LC_ALL=C.UTF-8 `
    -v "${work}:/usr/src" `
    -v "C:/ci-cache/deps:/deps:ro" `
    eclipse-temurin:21-jre `
    java "-Dfile.encoding=UTF-8" "-Dsun.jnu.encoding=UTF-8" -jar "/deps/bsl-language-server-$ver-exec.jar" `
    -a -s /usr/src/edt/benchmark/src -o /usr/src/build/sonar -r json -c /usr/src/.bsl-language-server.json
  if ($LASTEXITCODE -ne 0) {
    throw "BSL Language Server failed with exit code $LASTEXITCODE"
  }
}
if (-not (Test-Path "build\sonar\bsl-json.json")) {
  throw "Expected report build\sonar\bsl-json.json was not produced"
}
Write-Host ("BSL LS finished in {0:N1}s" -f $sw.Elapsed.TotalSeconds)
if ($srcDir -eq "$PWD\edt\benchmark\src") {
  Copy-Item "build\sonar\bsl-json.json" $bslCacheFile -Force
  Get-ChildItem "C:\ci-cache\sonar" -Filter "bsl-json-*.json" | Sort-Object LastWriteTime -Descending | Select-Object -Skip 5 | Remove-Item -Force -ErrorAction SilentlyContinue
}
