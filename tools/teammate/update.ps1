# SNOW:MATE 확장 업데이트 (팀원 PC). 「업데이트.bat」을 두 번 누르면 이 스크립트가 돈다. Windows에 기본으로 있는 PowerShell만 쓴다.
# GitHub의 main에서 extension/ 폴더와 server/ 폴더를 받아 옆의 같은 폴더를 덮어쓴다(교수자 코드 preset.json, 데이터 data/, 키 .env는 그대로 둔다).
# manifest.json의 version_name에 받은 커밋을 적으면, 확장(background.js)이 30초 안에 이를 보고 스스로 다시 불러오고, 열려 있던 SNOWBOARD 화면은 저절로 새로고침된다(role.js).
# 설정(.updater/config.json: repo, branch, token)은 tools/make_extension_zip.py가 묶음을 만들 때 넣는다. 토큰은 이 저장소만 읽을 수 있는 키이고 레포에는 없다.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }

function Stop-WithMessage($text) {
  Write-Host ""
  Write-Host $text -ForegroundColor Red
  exit 1
}

$root = Split-Path -Parent $PSScriptRoot
$ext = Join-Path $root "extension"
$manifest = Join-Path $ext "manifest.json"
$cfgPath = Join-Path $PSScriptRoot "config.json"
if (-not (Test-Path $cfgPath)) { Stop-WithMessage "설정 파일이 없어요 (.updater\config.json). 하은 님께 새 묶음을 받아 주세요." }
$cfg = [IO.File]::ReadAllText($cfgPath) | ConvertFrom-Json
$headers = @{ Authorization = "Bearer $($cfg.token)"; Accept = "application/vnd.github+json"; "User-Agent" = "snowmate-updater"; "X-GitHub-Api-Version" = "2022-11-28" }
$api = if ($cfg.api) { $cfg.api } else { "https://api.github.com" }          # 시험할 때만 가짜 주소를 넣는다

Write-Host "최신 버전을 확인하는 중..."
try {
  $commit = Invoke-RestMethod -Uri "$api/repos/$($cfg.repo)/commits/$($cfg.branch)" -Headers $headers
} catch {
  $code = $null
  try { $code = [int]$_.Exception.Response.StatusCode } catch { }
  if ($code -eq 401 -or $code -eq 403 -or $code -eq 404) { Stop-WithMessage "GitHub 키가 만료됐거나 권한이 없어요 (HTTP $code). 하은 님께 알려 주세요." }
  Stop-WithMessage "인터넷 연결을 확인해 주세요. ($($_.Exception.Message))"
}
$sha = $commit.sha.Substring(0, 7)

$current = ""
if (Test-Path $manifest) {
  try { $current = ([IO.File]::ReadAllText($manifest) | ConvertFrom-Json).version_name } catch { }
}
if ($current -eq $sha) {
  Write-Host ""
  Write-Host "이미 최신이에요 ($sha)." -ForegroundColor Green
  exit 0
}

Write-Host "새 버전을 받는 중... ($sha)"
$tmp = Join-Path $env:TEMP ("snowmate-update-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
  $zip = Join-Path $tmp "src.zip"
  Invoke-WebRequest -Uri "$api/repos/$($cfg.repo)/zipball/$($commit.sha)" -Headers $headers -OutFile $zip -UseBasicParsing
  Expand-Archive -Path $zip -DestinationPath (Join-Path $tmp "src")
  $top = Get-ChildItem (Join-Path $tmp "src") -Directory | Select-Object -First 1
  $src = Join-Path $top.FullName "extension"
  if (-not (Test-Path (Join-Path $src "manifest.json"))) { Stop-WithMessage "받은 파일에 확장이 없어요. 하은 님께 알려 주세요." }

  # 1) manifest.json과 교수자 코드(preset.json)를 뺀 나머지를 똑같이 맞춘다 (없어진 파일은 지운다)
  if (-not (Test-Path $ext)) { New-Item -ItemType Directory -Path $ext | Out-Null }
  robocopy $src $ext /MIR /XF manifest.json preset.json /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { Stop-WithMessage "파일을 덮어쓰지 못했어요 (robocopy $LASTEXITCODE). Chrome을 닫고 다시 해 주세요." }

  # 2) manifest.json은 마지막에: 받은 커밋을 version_name으로 적는다. 확장은 이 값이 바뀐 것을 보고 다시 불러온다
  $text = [IO.File]::ReadAllText((Join-Path $src "manifest.json"))
  $text = [regex]::Replace($text, '\s*"version_name"\s*:\s*"[^"]*",?', '')
  $text = [regex]::Replace($text, '("version"\s*:\s*"[^"]*",)', ('$1' + "`n  `"version_name`": `"$sha`","), 1)
  [IO.File]::WriteAllText($manifest, $text, (New-Object Text.UTF8Encoding $false))

  # 3) 서버도 같은 커밋으로 (data/와 .env는 건드리지 않는다). 서버가 켜져 있으면 다시 켜야 새 서버가 돈다
  $srvSrc = Join-Path $top.FullName "server"
  if (Test-Path (Join-Path $srvSrc "main.py")) {
    robocopy $srvSrc (Join-Path $root "server") /MIR /XD __pycache__ /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { Stop-WithMessage "서버 파일을 덮어쓰지 못했어요 (robocopy $LASTEXITCODE). 서버 창을 닫고 다시 해 주세요." }
    Copy-Item (Join-Path $top.FullName "requirements.txt") (Join-Path $root "requirements.txt") -Force
    $srvPs = Join-Path $top.FullName "tools\teammate\server.ps1"
    if (Test-Path $srvPs) { Copy-Item $srvPs (Join-Path $PSScriptRoot "server.ps1") -Force }
    $srvBat = Join-Path $top.FullName "tools\teammate\서버켜기.bat"
    if (Test-Path $srvBat) { Copy-Item $srvBat (Join-Path $root "서버켜기.bat") -Force }
  }

  # 4) 이 업데이트 도구도 새것으로 (실행 중인 스크립트는 이미 읽혀 있어 덮어써도 된다)
  $newSelf = Join-Path $top.FullName "tools\teammate\update.ps1"
  if (Test-Path $newSelf) { Copy-Item $newSelf $PSCommandPath -Force }
} finally {
  Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host ""
Write-Host "업데이트했어요 ($sha)." -ForegroundColor Green
Write-Host "30초 안에 확장이 새로 불러와지고, 열려 있는 SNOWBOARD 화면은 저절로 새로고침돼요."
if (Test-Path (Join-Path $root "server")) { Write-Host "서버를 켜 두었다면 서버 창을 닫고 「서버켜기.bat」을 다시 눌러 주세요." }
exit 0
