# SNOW:MATE 서버 켜기 (팀원 PC). 「서버켜기.bat」을 두 번 누르면 이 스크립트가 돈다. Windows에 기본으로 있는 PowerShell만 쓴다.
# 처음 한 번: 파이썬 가상환경(.venv)을 만들고 패키지를 깔고, SNOWCHAT API 키를 물어 .env에 적는다. 그 뒤로는 바로 서버를 켠다.
# 서버는 이 PC 안(127.0.0.1:8790)에서만 열린다. 이 PC의 확장은 이 서버가 켜져 있으면 이쪽을 쓴다(background.js).
# 데이터(data/)와 키(.env)는 이 PC에만 있다. 「업데이트.bat」은 extension/과 server/만 바꾸고 이 둘은 건드리지 않는다.
$ErrorActionPreference = "Continue"          # 파이썬·pip가 stderr에 쓰는 경고를 오류로 보지 않는다 (성공 여부는 종료 코드로 본다)
$ProgressPreference = "SilentlyContinue"
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }

function Stop-WithMessage($text) {
  Write-Host ""
  Write-Host $text -ForegroundColor Red
  exit 1
}

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if (-not (Test-Path (Join-Path $root "server\main.py"))) { Stop-WithMessage "server 폴더가 없어요. 하은 님께 새 묶음을 받아 주세요." }

# 1) 파이썬 찾기 (3.10 이상). py 런처가 있으면 그것을, 없으면 PATH의 python
$python = $null
foreach ($cand in @(@("py", "-3.12"), @("py", "-3"), @("python"))) {
  try {
    # $exe, $rest = $cand 로 나누면 $rest가 배열이 아닌 문자열이 되어 @rest 뒤의 인자가 py에 안 넘어간다(py가 대화창으로 열려 멈춘다). 그래서 배열로 나눈다
    $exe = $cand[0]; $rest = @($cand | Select-Object -Skip 1)
    $v = & $exe @rest -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
    if ($LASTEXITCODE -eq 0 -and $v -match '^3\.(\d+)$' -and [int]$Matches[1] -ge 10) { $python = $cand; break }
  } catch { }
}
$venvPy = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
  if (-not $python) {
    Stop-WithMessage ("파이썬 3.10 이상이 필요해요.`n" +
      "https://www.python.org/downloads/ 에서 받아 설치하고, 설치 첫 화면의 「Add python.exe to PATH」를 꼭 체크해 주세요.`n" +
      "설치한 뒤 이 창을 닫고 「서버켜기.bat」을 다시 눌러 주세요.")
  }
  Write-Host "처음 한 번만: 파이썬 환경을 만드는 중... (1분쯤)"
  $exe = $python[0]; $rest = @($python | Select-Object -Skip 1)
  & $exe @rest -m venv (Join-Path $root ".venv")
  if ($LASTEXITCODE -ne 0 -or -not (Test-Path $venvPy)) { Stop-WithMessage "파이썬 환경을 만들지 못했어요. 위의 오류를 하은 님께 보내 주세요." }
}

# 2) 패키지: requirements.txt가 바뀌었을 때만 다시 깐다
$req = Join-Path $root "requirements.txt"
$mark = Join-Path $root ".venv\requirements.sha"
$want = (Get-FileHash $req -Algorithm SHA256 -ErrorAction Stop).Hash
$have = if (Test-Path $mark) { [IO.File]::ReadAllText($mark).Trim() } else { "" }
if ($want -ne $have) {
  Write-Host "필요한 패키지를 까는 중... (처음에는 2~3분)"
  & $venvPy -m pip install --disable-pip-version-check -q -r $req
  if ($LASTEXITCODE -ne 0) { Stop-WithMessage "패키지를 깔지 못했어요. 인터넷 연결을 확인하고 다시 눌러 주세요. 계속 안 되면 위의 오류를 하은 님께 보내 주세요." }
  [IO.File]::WriteAllText($mark, $want)
}

# 3) 키: .env에 GATEWAY_API_KEY가 없으면 묻는다 (화면에 보이지 않게 입력받는다)
$envPath = Join-Path $root ".env"
$hasKey = (Test-Path $envPath) -and ([IO.File]::ReadAllText($envPath) -match '(?m)^\s*GATEWAY_API_KEY\s*=\s*\S+')
if (-not $hasKey) {
  Write-Host ""
  Write-Host "하은 님께 받은 SNOWCHAT API 키를 붙여 넣고 Enter를 눌러 주세요 (입력한 글자는 보이지 않아요)."
  $secure = Read-Host "API 키" -AsSecureString
  $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)).Trim()
  if (-not $key) { Stop-WithMessage "키가 비어 있어요. 다시 눌러 주세요." }
  $lines = @(
    "# SNOW:MATE 서버 설정 (이 PC에만 둔다. 다른 사람에게 보내지 않는다)",
    "GATEWAY_API_KEY=$key",
    "# 이 PC에서만 교수자 화면(질문 리포트)을 코드 없이 연다",
    "OPEN_INSTRUCTOR=1",
    "# 가상 질문을 만들지 않는다 (크레딧을 아낀다)",
    "DEMO_SEED=0"
  )
  [IO.File]::WriteAllText($envPath, ($lines -join "`n") + "`n", (New-Object Text.UTF8Encoding $false))
  Write-Host "키를 저장했어요 (.env)." -ForegroundColor Green
}

# 4) 이미 켜져 있으면 또 켜지 않는다
try {
  $h = Invoke-RestMethod -Uri "http://127.0.0.1:8790/health" -TimeoutSec 2 -ErrorAction Stop
  if ($h.ok) { Write-Host ""; Write-Host "서버가 이미 켜져 있어요 (http://127.0.0.1:8790)." -ForegroundColor Green; exit 0 }
} catch { }

$env:PYTHONUTF8 = "1"
$env:SNOWMATE_DEV = "0"
Write-Host ""
Write-Host "SNOW:MATE 서버를 켰어요 (http://127.0.0.1:8790). 공부하는 동안 이 창을 열어 두세요. 창을 닫으면 꺼져요." -ForegroundColor Green
Write-Host "처음 여는 과목은 영상 페이지를 한 번 열어 두면 강의자료를 읽어 와요 (몇 분 걸릴 수 있어요)."
Write-Host ""
& $venvPy -m uvicorn server.main:app --host 127.0.0.1 --port 8790 --log-level warning
Write-Host ""
Write-Host "서버가 꺼졌어요. 위에 오류가 있으면 하은 님께 보내 주세요." -ForegroundColor Yellow
