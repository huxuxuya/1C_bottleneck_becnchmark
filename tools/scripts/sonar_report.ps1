$base = $env:SONAR_HOST_URL.TrimEnd('/')
$projKey = "1c_bottleneck_benchmark"
$headers = @{ Authorization = "Bearer $($env:SONAR_TOKEN)" }

try {
  function Invoke-SonarJson([string]$uri) {
    $r = Invoke-WebRequest -Uri $uri -Headers $headers -UseBasicParsing -TimeoutSec 15
    $json = [Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray())
    return ($json | ConvertFrom-Json)
  }

  $swRep = [Diagnostics.Stopwatch]::StartNew()
  $ce = $null
  for ($i = 0; $i -lt 90; $i++) {
    $ce = Invoke-SonarJson "$base/api/ce/component?component=$projKey"
    if (-not $ce.queue -or $ce.queue.Count -eq 0) {
      if ($ce.current -and $ce.current.status -in @("SUCCESS", "FAILED", "CANCELED")) { break }
    }
    Start-Sleep -Milliseconds 300
  }
  Write-Host ("Timing: CE wait = {0:N1}s (status=$($ce.current.status))" -f $swRep.Elapsed.TotalSeconds)
  $swRep.Restart()

  $scopeParam = ""
  $qgUrl = "$base/api/qualitygates/project_status?projectKey=$projKey"
  $dashUrl = "$base/dashboard?id=$projKey"
  if ("$env:EVENT_NAME" -eq "pull_request") {
    $pr = "$env:PR_NUMBER"
    $scopeParam = "&pullRequest=$pr"
    $qgUrl += "&pullRequest=$pr"
    $dashUrl += "&pullRequest=$pr"
  } else {
    $br = "$env:REF_NAME"
    $scopeParam = "&branch=$br"
    $qgUrl += "&branch=$br"
    $dashUrl += "&branch=$br"
  }

  $all = Invoke-SonarJson "$base/api/issues/search?componentKeys=$projKey&resolved=false&ps=1&facets=severities,types,rules,files$scopeParam"
  $new = Invoke-SonarJson "$base/api/issues/search?componentKeys=$projKey&resolved=false&ps=20&s=SEVERITY&asc=false&inNewCodePeriod=true&facets=severities,types$scopeParam"
  $errList = Invoke-SonarJson "$base/api/issues/search?componentKeys=$projKey&resolved=false&ps=15&s=SEVERITY&asc=false&severities=BLOCKER,CRITICAL$scopeParam"
  $topAnyList = Invoke-SonarJson "$base/api/issues/search?componentKeys=$projKey&resolved=false&ps=8&s=SEVERITY&asc=false$scopeParam"
  $qg = Invoke-SonarJson $qgUrl

  $histBranch = if ("$env:EVENT_NAME" -eq "pull_request") { "$env:BASE_REF" } else { "$env:REF_NAME" }
  $trend = @{}
  try {
    $hist = Invoke-SonarJson "$base/api/measures/search_history?component=$projKey&metrics=violations,bugs,vulnerabilities,code_smells&ps=2&branch=$histBranch"
    foreach ($m in $hist.measures) {
      $pts = @($m.history)
      if ($pts.Count -ge 2) {
        $prev = [int]$pts[$pts.Count - 2].value
        $curr = [int]$pts[$pts.Count - 1].value
        $delta = $curr - $prev
        $trend[$m.metric] = if ($delta -lt 0) { "``$delta`` (improved)" } elseif ($delta -gt 0) { "``+$delta`` (regressed)" } else { "``0``" }
      } elseif ($pts.Count -eq 1) {
        $trend[$m.metric] = "baseline"
      }
    }
  } catch {
    Write-Host "Trend history unavailable: $_"
  }

  function Get-FacetMap($resp, [string]$prop) {
    $m = @{}
    $f = $resp.facets | Where-Object { $_.property -eq $prop } | Select-Object -First 1
    if ($f) { foreach ($v in $f.values) { $m[$v.val] = [int]$v.count } }
    return $m
  }

  function Format-IssueTable($issueList, [string]$emptyText) {
    $out = @()
    if ($issueList -and $issueList.Count -gt 0) {
      $out += "| Severity | Type | File:Line | Rule | Message |"
      $out += "|---|---|---|---|---|"
      foreach ($iss in $issueList) {
        $file = ($iss.component -replace "^$([regex]::Escape($projKey)):", '')
        $loc = if ($iss.line) { "${file}:$($iss.line)" } else { $file }
        $encFile = (($file -split '/') | ForEach-Object { [uri]::EscapeDataString($_) }) -join '/'
        $ghUrl = "https://github.com/$env:GITHUB_REPO/blob/$env:COMMIT_SHA/$encFile"
        if ($iss.line) { $ghUrl += "#L$($iss.line)" }
        $locCell = "[``$loc``]($ghUrl)"
        $msg = ($iss.message -replace '\|', '\|' -replace "`r?`n", ' ')
        if ($msg.Length -gt 120) { $msg = $msg.Substring(0, 117) + "..." }
        $out += "| ``$($iss.severity)`` | ``$($iss.type)`` | $locCell | ``$($iss.rule)`` | $msg |"
      }
    } else {
      $out += $emptyText
    }
    return $out
  }

  $allSev = Get-FacetMap $all 'severities'
  $newSev = Get-FacetMap $new 'severities'
  $allType = Get-FacetMap $all 'types'
  $newType = Get-FacetMap $new 'types'
  $topRules = ($all.facets | Where-Object { $_.property -eq 'rules' }).values
  $topFiles = ($all.facets | Where-Object { $_.property -eq 'files' }).values | Select-Object -First 10

  # Per-rule baseline comparison stored on runner cache (works for both main and each PR)
  $baselineDir = "C:\ci-cache\sonar"
  New-Item -ItemType Directory -Force -Path $baselineDir | Out-Null
  $isPr = ("$env:EVENT_NAME" -eq "pull_request")
  $safeBranch = if ($isPr) {
    "pr-$env:PR_NUMBER"
  } else {
    ($histBranch -replace '[^a-zA-Z0-9._-]', '_')
  }
  $baselineLabel = if ($isPr) { "PR #$env:PR_NUMBER" } else { $histBranch }
  $baselineFile = Join-Path $baselineDir "rules-baseline-$safeBranch.json"
  $prevRules = @{}
  if (Test-Path $baselineFile) {
    try {
      $prevObj = Get-Content $baselineFile -Raw -Encoding UTF8 | ConvertFrom-Json
      foreach ($p in $prevObj.PSObject.Properties) { $prevRules[$p.Name] = [int]$p.Value }
    } catch {
      Write-Host "Could not read rule baseline: $_"
    }
  }
  $currRules = @{}
  foreach ($r in $topRules) { $currRules[$r.val] = [int]$r.count }
  $ruleChanges = @()
  $hasRuleBaseline = ($prevRules.Count -gt 0 -and ($isPr -or "$env:SCAN_MODE" -eq "full"))
  if ($hasRuleBaseline) {
    $prevTotal = 0
    foreach ($k in $prevRules.Keys) { $prevTotal += [int]$prevRules[$k] }
    $currTotal = [int]$all.total
    $totDelta = $currTotal - $prevTotal
    $trend['violations'] = if ($totDelta -lt 0) {
      "``$totDelta`` (improved vs prev $baselineLabel)"
    } elseif ($totDelta -gt 0) {
      "``+$totDelta`` (regressed vs prev $baselineLabel)"
    } else {
      "``0`` (same as prev $baselineLabel)"
    }
    $allRuleKeys = @($currRules.Keys + $prevRules.Keys | Sort-Object -Unique)
    foreach ($rk in $allRuleKeys) {
      $pv = if ($prevRules.ContainsKey($rk)) { [int]$prevRules[$rk] } else { 0 }
      $cv = if ($currRules.ContainsKey($rk)) { [int]$currRules[$rk] } else { 0 }
      $d = $cv - $pv
      if ($d -ne 0) {
        $ruleChanges += [PSCustomObject]@{ Rule = $rk; Prev = $pv; Curr = $cv; Delta = $d }
      }
    }
    $ruleChanges = @($ruleChanges | Sort-Object Delta)
  }
  # Update baseline on PR scans and on full branch pushes
  if ($isPr -or "$env:SCAN_MODE" -eq "full") {
    $currRules | ConvertTo-Json -Depth 3 | Set-Content -Path $baselineFile -Encoding UTF8
  }

  $metricKeys = "ncloc,files,sqale_index,reliability_rating,security_rating,sqale_rating,duplicated_lines_density,cognitive_complexity,complexity,security_hotspots"
  $mMap = @{}
  try {
    $measUrl = "$base/api/measures/component?component=$projKey&metricKeys=$metricKeys"
    if ("$env:EVENT_NAME" -eq "pull_request") {
      $measUrl += "&pullRequest=$env:PR_NUMBER"
    } else {
      $measUrl += "&branch=$env:REF_NAME"
    }
    $measResp = Invoke-SonarJson $measUrl
    foreach ($ms in $measResp.component.measures) { $mMap[$ms.metric] = $ms.value }
  } catch {
    Write-Host "Extended measures unavailable: $_"
  }

  function Get-RatingLetter([string]$val) {
    switch ($val) {
      '1.0' { return 'A' }
      '2.0' { return 'B' }
      '3.0' { return 'C' }
      '4.0' { return 'D' }
      '5.0' { return 'E' }
      '1'   { return 'A' }
      '2'   { return 'B' }
      '3'   { return 'C' }
      '4'   { return 'D' }
      '5'   { return 'E' }
      default { return '-' }
    }
  }
  function Get-RatingColor([string]$letter) {
    switch ($letter) {
      'A' { return 'brightgreen' }
      'B' { return 'green' }
      'C' { return 'yellow' }
      'D' { return 'orange' }
      'E' { return 'red' }
      default { return 'lightgrey' }
    }
  }
  function Format-Debt([string]$minutesStr) {
    if (-not $minutesStr) { return '-' }
    $mins = [int]$minutesStr
    if ($mins -le 0) { return '0min' }
    $days = [int][math]::Floor($mins / 480)
    $rem = $mins % 480
    $hrs = [int][math]::Floor($rem / 60)
    $m = $rem % 60
    if ($days -gt 0) { return "${days}d ${hrs}h" }
    if ($hrs -gt 0) { return "${hrs}h ${m}m" }
    return "${m}min"
  }
  function Format-Num([string]$v) {
    if (-not $v) { return '-' }
    $n = [double]$v
    $ic = [cultureinfo]::InvariantCulture
    if ($n -ge 1000) { return [string]::Format($ic, "{0:N1}k", ($n / 1000)) }
    return [string]::Format($ic, "{0:N0}", $n)
  }

  $relR = Get-RatingLetter $mMap['reliability_rating']
  $secR = Get-RatingLetter $mMap['security_rating']
  $mntR = Get-RatingLetter $mMap['sqale_rating']
  $debtTxt = Format-Debt $mMap['sqale_index']
  $debtBadge = [uri]::EscapeDataString($debtTxt)
  $dupVal = if ($mMap['duplicated_lines_density']) { [string]::Format([cultureinfo]::InvariantCulture, "{0:N1}%", [double]$mMap['duplicated_lines_density']) } else { '-' }
  $dupBadge = [uri]::EscapeDataString($dupVal)
  $locTxt = Format-Num $mMap['ncloc']
  $locBadge = [uri]::EscapeDataString($locTxt)
  $cogTxt = Format-Num $mMap['cognitive_complexity']
  $cycTxt = Format-Num $mMap['complexity']
  $hotTxt = if ($mMap['security_hotspots']) { $mMap['security_hotspots'] } else { '0' }
  $filesTxt = if ($mMap['files']) { $mMap['files'] } else { '-' }

  $qgBadge = switch ($qg.projectStatus.status) {
    'OK'    { 'PASSED (`OK`)' }
    'ERROR' { 'FAILED (`ERROR`)' }
    default { "``$($qg.projectStatus.status)``" }
  }
  $qgColor = if ($qg.projectStatus.status -eq 'OK') { 'brightgreen' } else { 'red' }
  $qgShort = if ($qg.projectStatus.status -eq 'OK') { 'PASSED' } else { 'FAILED' }
  $newColor = if ($new.total -eq 0) { 'brightgreen' } elseif ([int]$newSev['BLOCKER'] -gt 0 -or [int]$newSev['CRITICAL'] -gt 0) { 'red' } else { 'yellow' }

  $badgeBar = @(
    "![Quality Gate](https://img.shields.io/badge/Quality_Gate-${qgShort}-${qgColor}?style=flat-square)",
    "![New Issues](https://img.shields.io/badge/New_Issues-$($new.total)-${newColor}?style=flat-square)",
    "![Reliability](https://img.shields.io/badge/Reliability-${relR}-$(Get-RatingColor $relR)?style=flat-square)",
    "![Security](https://img.shields.io/badge/Security-${secR}-$(Get-RatingColor $secR)?style=flat-square)",
    "![Maintainability](https://img.shields.io/badge/Maintainability-${mntR}-$(Get-RatingColor $mntR)?style=flat-square)",
    "![Tech Debt](https://img.shields.io/badge/Tech_Debt-${debtBadge}-blue?style=flat-square)",
    "![Duplications](https://img.shields.io/badge/Duplications-${dupBadge}-informational?style=flat-square)",
    "![LOC](https://img.shields.io/badge/LOC-${locBadge}-lightgrey?style=flat-square)"
  ) -join ' '

  $vDelta = if ($trend['violations']) { $trend['violations'] } else { "-" }
  $bDelta = if ($trend['bugs']) { $trend['bugs'] } else { "-" }
  $vuDelta = if ($trend['vulnerabilities']) { $trend['vulnerabilities'] } else { "-" }
  $csDelta = if ($trend['code_smells']) { $trend['code_smells'] } else { "-" }

  # Cockpit verdict + noise separation + per-PR trend history (pure ASCII)
  $bugCnt = [int]$allType['BUG']
  $vulnCnt = [int]$allType['VULNERABILITY']
  $bcCnt = [int]$allSev['BLOCKER'] + [int]$allSev['CRITICAL']
  $unusedNoise = 0
  if ($currRules.ContainsKey('bsl-language-server:UnusedLocalVariable')) {
    $unusedNoise = [int]$currRules['bsl-language-server:UnusedLocalVariable']
  }
  $actionableCnt = [Math]::Max(0, [int]$all.total - $unusedNoise)
  $verdictBadge = if ($bugCnt -gt 0 -or $vulnCnt -gt 0 -or $bcCnt -gt 0) {
    "![STOP](https://img.shields.io/badge/VERDICT-STOP_FIX_BLOCKERS-red?style=for-the-badge)"
  } elseif ($actionableCnt -gt 0) {
    "![ATTENTION](https://img.shields.io/badge/VERDICT-ATTENTION_MINOR_ITEMS-yellow?style=for-the-badge)"
  } else {
    "![READY](https://img.shields.io/badge/VERDICT-READY_TO_MERGE-brightgreen?style=for-the-badge)"
  }
  $verdictTxt = if ($bugCnt -gt 0 -or $vulnCnt -gt 0 -or $bcCnt -gt 0) {
    "STOP - fix Bugs ($bugCnt), Vulnerabilities ($vulnCnt), Blocker/Critical ($bcCnt) before merge."
  } elseif ($actionableCnt -gt 0) {
    "0 Bugs, 0 Blocker/Critical, $actionableCnt actionable minor item(s) (+ $unusedNoise form-attribute noise)."
  } else {
    "ALL CLEAR - 0 Bugs, 0 Blocker/Critical, 0 actionable issues."
  }

  $shortSha = "$env:COMMIT_SHA"
  if ($shortSha.Length -gt 7) { $shortSha = $shortSha.Substring(0, 7) }
  $trendFile = Join-Path $baselineDir "trend-$safeBranch.json"
  $trendPts = @()
  if (Test-Path $trendFile) {
    try {
      $loaded = Get-Content $trendFile -Raw -Encoding UTF8 | ConvertFrom-Json
      $trendPts = @($loaded)
    } catch {
      Write-Host "Could not read trend file: $_"
    }
  }
  $trendPts += [PSCustomObject]@{ sha = $shortSha; total = [int]$all.total; actionable = $actionableCnt }
  if ($trendPts.Count -gt 8) {
    $trendPts = @($trendPts | Select-Object -Last 8)
  }
  $trendPts | ConvertTo-Json -Depth 3 | Set-Content -Path $trendFile -Encoding UTF8

  $trendChart = @()
  if ($trendPts.Count -ge 2) {
    $xLabels = ($trendPts | ForEach-Object { '"' + $_.sha + '"' }) -join ', '
    $yVals = ($trendPts | ForEach-Object { [int]$_.total }) -join ', '
    $yMax = [int](($trendPts | Measure-Object -Property total -Maximum).Maximum) + 10
    $trendChart = @(
      "### Open Issues Trend ($baselineLabel)",
      '```mermaid',
      'xychart-beta',
      '    title "Open Issues by Scan (resolved=false)"',
      "    x-axis [$xLabels]",
      "    y-axis `"issues`" 0 --> $yMax",
      "    line [$yVals]",
      '```',
      ""
    )
  }

  $topActions = @()
  if ($bugCnt -gt 0 -or $vulnCnt -gt 0 -or $bcCnt -gt 0) {
    $topActions = @($errList.issues | Select-Object -First 3)
  } elseif ($actionableCnt -gt 0) {
    $topActions = @($new.issues | Where-Object { $_.rule -ne 'bsl-language-server:UnusedLocalVariable' } | Select-Object -First 3)
  }

  $deltaGauge = if ($hasRuleBaseline) {
    if ($totDelta -lt 0) { "**$totDelta** (down)" } elseif ($totDelta -gt 0) { "**+$totDelta** (up)" } else { "**0**" }
  } else {
    "baseline"
  }

  $lines = @(
    "<!-- sonar-bsl-report -->",
    "## Pilot Cockpit: ``$projKey`` ($baselineLabel)",
    "",
    "$verdictBadge  **$verdictTxt**",
    "",
    "| Bugs | Blocker / Crit | Vuln | Actionable | Form Noise | Tech Debt | Duplications | Delta |",
    "| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    "| **$bugCnt** ($relR) | **$bcCnt** | **$vulnCnt** ($secR) | **$actionableCnt** | $unusedNoise | **$debtTxt** ($mntR) | **$dupVal** | $deltaGauge |",
    "",
    $badgeBar,
    "",
    "> Branch/PR: ``$histBranch`` | Mode: ``$env:SCAN_MODE`` | CE: ``$($ce.current.status)`` | Files: **$filesTxt** | [Open SonarQube Dashboard]($dashUrl)",
    ""
  )
  if ($topActions.Count -gt 0) {
    $lines += "### Next Actions (Top 3)"
    $lines += Format-IssueTable $topActions "All clear - safe to merge."
    $lines += ""
  } else {
    $lines += "### Next Actions"
    $lines += "All clear - safe to merge."
    $lines += ""
  }
  if ($trendChart.Count -gt 0) {
    $lines += $trendChart
  }
  $lines += @(
    "### Key Metrics Scorecard",
    "",
    "| Metric | Current | Delta vs previous | Rating / Breakdown |",
    "|---|---:|---|---|",
    "| **Quality Gate** | $qgBadge | ``$env:SCAN_MODE`` | CE: ``$($ce.current.status)`` |",
    "| **New Issues (New Code)** | **$($new.total)** | - | BLOCKER: **$([int]$newSev['BLOCKER'])** / CRITICAL: **$([int]$newSev['CRITICAL'])** / MAJOR: **$([int]$newSev['MAJOR'])** |",
    "| **Total Issues (Overall)** | **$($all.total)** | $vDelta | $($topRules.Count) rule types |",
    "| **Bugs** | **$([int]$allType['BUG'])** | $bDelta | Reliability: **$relR** |",
    "| **Vulnerabilities** | **$([int]$allType['VULNERABILITY'])** | $vuDelta | Security: **$secR** |",
    "| **Security Hotspots** | **$hotTxt** | - | Review in dashboard |",
    "| **Code Smells** | **$([int]$allType['CODE_SMELL'])** | $csDelta | Maintainability: **$mntR** |",
    "| **Technical Debt** | **$debtTxt** | - | Effort to resolve smells |",
    "| **Duplicated Lines** | **$dupVal** | - | Target < 3.0% |",
    "| **Lines of Code (NCLOC)** | **$locTxt** | - | Files: **$filesTxt** |",
    "| **Cognitive Complexity** | **$cogTxt** | - | Cyclomatic: **$cycTxt** |",
    ""
  )

  $lines += "### New Issues (New Code)"
  $lines += Format-IssueTable $new.issues "No new issues found in the New Code period."
  $lines += ""

  if ($ruleChanges.Count -gt 0) {
    $lines += "### Rule Changes vs Previous Scan ($baselineLabel)"
    $lines += "| Rule | Previous | Current | Delta |"
    $lines += "|---|---:|---:|---:|"
    foreach ($rc in $ruleChanges) {
      $dText = if ($rc.Delta -lt 0) { "**$($rc.Delta)** (improved)" } else { "**+$($rc.Delta)** (regressed)" }
      $lines += "| ``$($rc.Rule)`` | $($rc.Prev) | $($rc.Curr) | $dText |"
    }
    $lines += ""
  } elseif ($hasRuleBaseline) {
    $lines += "### Rule Changes vs Previous Scan ($baselineLabel)"
    $lines += "No rule count changes vs previous baseline."
    $lines += ""
  }

  $lines += "<details><summary>Critical & Blocker errors ($($errList.total) total, showing top 15)</summary>"
  $lines += ""
  $lines += Format-IssueTable $errList.issues "No BLOCKER or CRITICAL issues found."
  $lines += ""
  $lines += "</details>"
  $lines += ""

  if ([int]$all.total -gt 0) {
    $lines += "<details><summary>Visual charts (By Severity & By Type)</summary>"
    $lines += ""
    $lines += '```mermaid'
    $lines += 'pie showData'
    $lines += '  title Issues by Severity'
    foreach ($s in @('BLOCKER', 'CRITICAL', 'MAJOR', 'MINOR', 'INFO')) {
      $sv = [int]$allSev[$s]
      if ($sv -gt 0) { $lines += "  ""$s"" : $sv" }
    }
    $lines += '```'
    $lines += ""
    $lines += '```mermaid'
    $lines += 'pie showData'
    $lines += '  title Issues by Type'
    foreach ($t in @('BUG', 'VULNERABILITY', 'CODE_SMELL')) {
      $tv = [int]$allType[$t]
      if ($tv -gt 0) { $lines += "  ""$t"" : $tv" }
    }
    $lines += '```'
    $lines += ""
    $lines += "</details>"
    $lines += ""
  }

  $lines += "<details><summary>Overall statistics (Quality Gate, breakdown, top files & all $($topRules.Count) rules)</summary>"
  $lines += ""
  if ($qg.projectStatus.conditions -and $qg.projectStatus.conditions.Count -gt 0) {
    $lines += "#### Quality Gate Conditions"
    $lines += "| Metric | Actual | Threshold | Status |"
    $lines += "|---|---|---|---|"
    foreach ($c in $qg.projectStatus.conditions) {
      $st = if ($c.status -eq 'OK') { 'OK' } else { "**$($c.status)**" }
      $lines += "| ``$($c.metricKey)`` | $($c.actualValue) | $($c.comparator) $($c.errorThreshold) | $st |"
    }
    $lines += ""
  }

  $lines += "#### Summary: New vs Overall"
  $lines += "| Severity | New | Overall |"
  $lines += "|---|---:|---:|"
  foreach ($s in @('BLOCKER', 'CRITICAL', 'MAJOR', 'MINOR', 'INFO')) {
    $lines += "| ``$s`` | $([int]$newSev[$s]) | $([int]$allSev[$s]) |"
  }
  $lines += ""
  $lines += "| Type | New | Overall |"
  $lines += "|---|---:|---:|"
  foreach ($t in @('BUG', 'VULNERABILITY', 'CODE_SMELL')) {
    $lines += "| ``$t`` | $([int]$newType[$t]) | $([int]$allType[$t]) |"
  }
  $lines += ""

  if ($topFiles -and $topFiles.Count -gt 0) {
    $lines += "#### Top 10 files by issue count"
    $lines += "| File | Issues |"
    $lines += "|---|---:|"
    foreach ($f in $topFiles) {
      $fn = ($f.val -replace "^$([regex]::Escape($projKey)):", '')
      $lines += "| ``$fn`` | $($f.count) |"
    }
    $lines += ""
  }

  if ($topRules -and $topRules.Count -gt 0) {
    $lines += "#### All rules ($($topRules.Count) rule types)"
    $lines += "| Rule | Count | Delta |"
    $lines += "|---|---:|---:|"
    foreach ($r in $topRules) {
      $dCell = "-"
      if ($hasRuleBaseline) {
        $pv = if ($prevRules.ContainsKey($r.val)) { [int]$prevRules[$r.val] } else { 0 }
        $d = [int]$r.count - $pv
        $dCell = if ($d -lt 0) { "$d" } elseif ($d -gt 0) { "+$d" } else { "0" }
      }
      $lines += "| ``$($r.val)`` | $($r.count) | $dCell |"
    }
    $lines += ""
  }
  $lines += "</details>"

  # Export rich Sonar audit JSON & compare against main snapshot (pure ASCII)
  $sonarAuditPath = Join-Path "build/sonar" "sonar-audit-data.json"
  $mainSnapPath = Join-Path $baselineDir "snapshot-main.json"
  $mainSnap = $null
  if (Test-Path $mainSnapPath) {
    try {
      $mainSnap = Get-Content $mainSnapPath -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
      Write-Host "Could not read main sonar snapshot: $_"
    }
  }
  $deltaObj = @{
    has_baseline = ($null -ne $mainSnap)
    baseline_label = "main"
    total_issues = $null
    bugs = $null
    code_smells = $null
    sqale_index = $null
    rule_changes = @()
  }
  if ($null -ne $mainSnap) {
    $mTypes = $mainSnap.types
    $deltaObj.total_issues = [int]$all.total - [int]$mainSnap.total_issues
    $deltaObj.bugs = [int]$allType['BUG'] - [int]($mTypes.BUG)
    $deltaObj.code_smells = [int]$allType['CODE_SMELL'] - [int]($mTypes.CODE_SMELL)
    if ($mMap['sqale_index'] -and $null -ne $mainSnap.sqale_index) {
      $deltaObj.sqale_index = [int]$mMap['sqale_index'] - [int]$mainSnap.sqale_index
    }
    $mRules = @{}
    if ($mainSnap.top_rules) {
      foreach ($mr in $mainSnap.top_rules) { $mRules[$mr.val] = [int]$mr.count }
    }
    $allRk = @($currRules.Keys + $mRules.Keys | Sort-Object -Unique)
    $rChg = @()
    foreach ($rk in $allRk) {
      $pv = if ($mRules.ContainsKey($rk)) { [int]$mRules[$rk] } else { 0 }
      $cv = if ($currRules.ContainsKey($rk)) { [int]$currRules[$rk] } else { 0 }
      $dv = $cv - $pv
      if ($dv -ne 0) { $rChg += @{ rule = $rk; prev = $pv; curr = $cv; delta = $dv } }
    }
    $deltaObj.rule_changes = @($rChg | Sort-Object { [Math]::Abs($_.delta) } -Descending | Select-Object -First 6)
  }

  $topIssuesList = @()
  $seenKeys = @{}
  foreach ($iss in (@($errList.issues) + @($new.issues) + @($topAnyList.issues))) {
    if (-not $iss -or -not $iss.key) { continue }
    if ($seenKeys.ContainsKey($iss.key)) { continue }
    $seenKeys[$iss.key] = $true
    $fn = ($iss.component -replace "^$([regex]::Escape($projKey)):", '')
    $loc = if ($iss.line) { "${fn}:$($iss.line)" } else { $fn }
    $topIssuesList += @{
      severity = "$($iss.severity)"
      rule     = "$($iss.rule)"
      location = $loc
      message  = ($iss.message -replace "`r?`n", ' ')
    }
    if ($topIssuesList.Count -ge 8) { break }
  }

  $auditObj = @{
    sha = "$env:COMMIT_SHA"
    scan_mode = "$env:SCAN_MODE"
    quality_gate = "$($qg.projectStatus.status)"
    total_issues = [int]$all.total
    new_issues = [int]$new.total
    types = $allType
    severities = $allSev
    sqale_index = $(if ($mMap['sqale_index']) { [int]$mMap['sqale_index'] } else { $null })
    sqale_rating = $mntR
    reliability_rating = $relR
    security_rating = $secR
    duplicated_lines_density = $(if ($mMap['duplicated_lines_density']) { [double]$mMap['duplicated_lines_density'] } else { $null })
    security_hotspots = $(if ($mMap['security_hotspots']) { [int]$mMap['security_hotspots'] } else { 0 })
    ncloc = $locTxt
    top_files = @($topFiles | ForEach-Object { @{ val = $_.val; count = [int]$_.count } })
    top_rules = @($topRules | Select-Object -First 15 | ForEach-Object { @{ val = $_.val; count = [int]$_.count } })
    top_issues = $topIssuesList
    delta_vs_main = $deltaObj
  }
  New-Item -ItemType Directory -Force -Path "build/sonar" | Out-Null
  [System.IO.File]::WriteAllText($sonarAuditPath, ($auditObj | ConvertTo-Json -Depth 6), [System.Text.UTF8Encoding]::new($false))
  if (-not $isPr -and "$env:REF_NAME" -eq "main" -and "$env:SCAN_MODE" -eq "full") {
    Copy-Item $sonarAuditPath $mainSnapPath -Force
  }

  $md = $lines -join "`n"
  # Render clean 5-board Big4/Gartner pack via Python when available
  $pyCmd = Get-Command python -ErrorAction SilentlyContinue
  if (-not $pyCmd) { $pyCmd = Get-Command python3 -ErrorAction SilentlyContinue }
  if ($pyCmd -and (Test-Path "tools/scripts/ci_audit_boards.py")) {
    $boardsOut = (Resolve-Path (New-Item -ItemType Directory -Force -Path (Join-Path "build/sonar" "boards"))).Path
    $env:PYTHONUTF8 = '1'
    & $pyCmd.Source "tools/scripts/ci_audit_boards.py" --sonar-json $sonarAuditPath --out-dir $boardsOut
    $svgs = @(Get-ChildItem $boardsOut -Filter "board-*.svg" -ErrorAction SilentlyContinue)
    $subDir = if ($isPr) { "sonar-pr-$env:PR_NUMBER" } else { "sonar-main" }
    $baseUrl = ""
    if ($svgs.Count -gt 0 -and $env:GH_TOKEN -and $env:GITHUB_REPO) {
      $swPrev = [Diagnostics.Stopwatch]::StartNew()
      $prevDir = "C:\ci-cache\ci-previews-sonar"
      $remote = "https://x-access-token:$($env:GH_TOKEN)@github.com/$($env:GITHUB_REPO).git"
      if (-not (Test-Path (Join-Path $prevDir ".git"))) {
        New-Item -ItemType Directory -Force -Path $prevDir | Out-Null
        Push-Location $prevDir
        try {
          git init -q
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
          git remote add origin $remote
        } finally { Pop-Location }
      }
      Push-Location $prevDir
      try {
        git remote set-url origin $remote
        git fetch --quiet --depth=1 origin ci-previews-sonar *>$null
        if ($LASTEXITCODE -eq 0) {
          git checkout -q -f -B ci-previews-sonar FETCH_HEAD
        } else {
          $global:LASTEXITCODE = 0
          git checkout -q --orphan ci-previews-sonar
        }
        $dst = Join-Path $prevDir $subDir
        if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
        New-Item -ItemType Directory -Force -Path $dst | Out-Null
        foreach ($f in $svgs) { Copy-Item $f.FullName (Join-Path $dst $f.Name) -Force }
        git add -A $subDir
        $dirty = (git status --porcelain -- $subDir)
        if ($dirty) {
          git commit -q -m "ci(previews): update sonar audit boards ($subDir)" 2>$null
          if ($LASTEXITCODE -eq 0) { git push --quiet -f origin ci-previews-sonar }
        }
        if ($LASTEXITCODE -eq 0) {
          $previewSha = (git rev-parse HEAD).Trim()
          $baseUrl = "https://raw.githubusercontent.com/$($env:GITHUB_REPO)/$previewSha/$subDir"
        }
      } finally {
        Pop-Location
        $global:LASTEXITCODE = 0
      }
      Write-Host ("Timing: ci-previews push = {0:N1}s" -f $swPrev.Elapsed.TotalSeconds)
    }
    if ($baseUrl) {
      $vTag = "$($env:GITHUB_RUN_ID)-$($env:GITHUB_RUN_ATTEMPT)"
      $bLines = @(
        "<!-- sonar-bsl-report -->",
        "## SonarQube & BSL Audit - **$($qg.projectStatus.status)**",
        "",
        "![Executive Board]($baseUrl/board-scorecard.svg?v=$vTag)",
        "",
        "![Control Objectives Matrix]($baseUrl/board-matrix.svg?v=$vTag)",
        "",
        "![Issue Hotspots by Module]($baseUrl/board-sonar-modules.svg?v=$vTag)",
        "",
        "![Issue Types and Rules]($baseUrl/board-sonar-rules.svg?v=$vTag)",
        "",
        "![Top Errors and Findings]($baseUrl/board-sonar-top-issues.svg?v=$vTag)",
        "",
        "![Delta vs main]($baseUrl/board-sonar-delta.svg?v=$vTag)",
        "",
        "[Open SonarQube Dashboard]($dashUrl)"
      )
      $md = ($bLines -join "`n") + "`n"
    }
  }
  $md | Out-File -FilePath $env:GITHUB_STEP_SUMMARY -Append -Encoding utf8
  Write-Host $md

  if ("$env:EVENT_NAME" -eq "pull_request") {
    $prNum = "$env:PR_NUMBER"
    $api = "https://api.github.com/repos/$env:GITHUB_REPO/issues/$prNum/comments"
    $ghHeaders = @{
      Authorization = "Bearer $env:GH_TOKEN"
      Accept = "application/vnd.github+json"
      "User-Agent" = "sonar-ci"
    }
    $rawComments = Invoke-RestMethod -Uri "${api}?per_page=100" -Headers $ghHeaders -TimeoutSec 15
    $allMatches = @($rawComments) | ForEach-Object { $_ } |
      Where-Object { $_.body -like "*<!-- sonar-bsl-report -->*" } | Sort-Object id
    $existing = $allMatches | Select-Object -First 1
    $extras = @($allMatches | Select-Object -Skip 1)
    $payload = @{ body = $md } | ConvertTo-Json -Depth 3
    if ($existing) {
      $patchUrl = "https://api.github.com/repos/$env:GITHUB_REPO/issues/comments/$($existing.id)"
      Invoke-RestMethod -Method Patch -Uri $patchUrl -Headers $ghHeaders -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($payload)) -TimeoutSec 15 | Out-Null
      Write-Host "Updated PR #$prNum comment $($existing.id)"
      foreach ($dup in $extras) {
        $delUrl = "https://api.github.com/repos/$env:GITHUB_REPO/issues/comments/$($dup.id)"
        Invoke-RestMethod -Method Delete -Uri $delUrl -Headers $ghHeaders -TimeoutSec 15 | Out-Null
        Write-Host "Deleted duplicate PR #$prNum comment $($dup.id)"
      }
    } else {
      Invoke-RestMethod -Method Post -Uri $api -Headers $ghHeaders -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($payload)) -TimeoutSec 15 | Out-Null
      Write-Host "Posted SonarQube comment to PR #$prNum"
    }
  }
} catch {
  Write-Host "Could not fetch full SonarQube report via API: $_"
  "## SonarQube Report`nCould not query API: $_`nDashboard: $base/dashboard?id=$projKey" |
    Out-File -FilePath $env:GITHUB_STEP_SUMMARY -Append -Encoding utf8
}
