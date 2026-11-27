# SNOW:MATE

강의 영상의 막힌 자리에서 그 장면을 아는 AI에게 묻고, 그 질문이 모여 교수자의 강의 개선 단서가 되는 서비스.
숙명여자대학교 2026 SNOWCHAT AI 서비스 경진대회 출품작 (팀 원투펀치).

## 실행
```bash
pip install -r requirements.txt
cp .env.example .env        # GATEWAY_API_KEY(SNOWCHAT API 키)와 INSTRUCTOR_KEY(교수자 접근 코드)를 넣는다
# 개발용 키(DEV_GATEWAY_API_KEY, 선택)를 따로 넣으면 서비스와 개발 사용량을 나눠 볼 수 있다: python -X utf8 -m tools.usage_report
python -m uvicorn server.main:app --host 127.0.0.1 --port 8790
```
Windows에서는 `start-server.bat`을 더블클릭해도 된다: 같은 명령을 개발 모드를 끄고(`SNOWMATE_DEV=0`) 켠다. 위 명령은 `.env`의 `SNOWMATE_DEV` 값을 그대로 따른다(ADR-0051).
강의자료는 학생이 SNOWBOARD 영상 보기 페이지를 열면 확장 프로그램이 같은 장의 PDF를 찾아 서버로 올린다. 직접 넣을 때는 아래를 쓴다.
```bash
python -m server.ingest <영상ID> 강의자료.pdf --title "11주차 강의자료"     # 강의자료(PDF)
python -m server.ingest <영상ID> 대본.srt                          # 교수님 설명 대본 (있을 때)
```
영상 ID는 SNOWBOARD 영상 주소 `cmaker.sookmyung.ac.kr/em/<영상ID>`의 마지막 부분이다.
다른 사람이 자기 PC에서 써 보게 할 때: `start-demo.bat`을 더블클릭하면 서버와 Cloudflare 터널이 같이 켜지고 서버 주소와 교수자 코드가 나온다(`cloudflared.exe`는 레포 옆 `cloudflared/` 폴더나 PATH에 두거나 `CLOUDFLARED_PATH`로 알려 준다). 상대에게는 `python -X utf8 -m tools.make_extension_zip`으로 만든 묶음(`output/snowmate-extension.zip`)을 한 번만 준다: 풀어서 `SNOWMATE/extension`을 크롬에 로드하고 팝업에 주소를 붙여 넣는다. 그 뒤 수정이 생기면 main에 올리기만 하면 되고, 상대는 `SNOWMATE/업데이트.bat`을 두 번 누른다(GitHub main에서 확장만 받아 덮어쓰고, 확장이 30초 안에 스스로 다시 불러온다). 묶음을 만들기 전에 `.env`에 `TEAMMATE_GITHUB_TOKEN`(이 저장소만 읽는 키)을 넣는다. 터널 주소는 `start-demo.bat`이 저장소의 `tunnel` 브랜치에 올리고 팀원 확장이 1분 안에 스스로 따라가므로 보내지 않아도 된다.
크롬 `chrome://extensions` → 개발자 모드 → **압축해제된 확장 프로그램을 로드** → `extension/` 선택.

- 학생 화면: 영상을 재생하면 오른쪽에 마스코트 버튼이 뜬다. 누르면 질문창(머리의 「복습」 아이콘에 이 강의·지난 강의의 보충 자료와 많이 나온 질문). 영상을 열면 지난 강의 복습을 권하는 말풍선, 끝나면 단원 정리. 강좌 화면에는 강좌 홈 질문(오른쪽 아래 마스코트)과 왼쪽 메뉴의 「내 학습 기록」.
- 교수자 화면: 툴바의 SNOW:MATE 팝업에서 「교수자」를 고르고 접근 코드를 넣으면 강의 페이지 왼쪽 메뉴에 「학생 질문 리포트」가 생긴다(질문 그래프, 많이 나온 주제, 보충 자료 만들기·올리기, 학기 전체). (시연용 전환 `F9`)
- 개발 모드(`SNOWMATE_DEV=1`)는 제출용 서버에서 끈다.

테스트: `python -m pytest -q tests` (API 키 없이 돈다)

측정과 도구 (키가 필요한 것은 `DEV_GATEWAY_API_KEY`로 돈다, 결과의 해석은 `docs/facts.md`):
- `eval/`: 답변·검색·질문 갈래·교차 검증 등 측정 스크립트 (`python -X utf8 -m eval.course_eval` 등)
- `tools/`: 영상 받아쓰기(`prepare_lecture`), 설치용 ZIP(`make_extension_zip`), 사용량(`usage_report`), 화면 E2E(`ext_e2e`)

> 상태: 기능(R1~R22, 취소한 R12·R16 제외) 구현 완료, 사용자·팀원 피드백 반영과 제출 전 점검까지 끝(11/27). 순서는 [계획](docs/plan.md)의 「지금 순서」.

## 문서
| 문서 | 내용 |
|---|---|
| [계획](docs/plan.md) | **지금 순서**, 작업 현황, 남은 일, 결정 로그, 위험 |
| [PRD](docs/prd.md) | 목표, 제약, 요구사항, 성공 기준, 미확인 사항 |
| [명세](docs/spec.md) | 코드에서 바로 안 보이는 것: 코드 지도, 어기면 안 되는 규칙, 한계 (현재 동작만) |
| [결정 기록](docs/decisions) | 갈림길마다 선택과 이유 (ADR) |
| [사실 기록](docs/facts.md) | 직접 확인한 사실만 (날짜, 방법) |

## 개발 규칙
[CLAUDE.md](CLAUDE.md)를 따른다. 커밋은 Conventional Commits, 브랜치는 `main` + 작업 브랜치.
