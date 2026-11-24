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
강의자료는 학생이 SNOWBOARD 영상 보기 페이지를 열면 확장 프로그램이 같은 장의 PDF를 찾아 서버로 올린다. 직접 넣을 때는 아래를 쓴다.
```bash
python -m server.ingest <영상ID> 제6장.pdf --title "뇌질환 제6장"     # 강의자료(PDF)
python -m server.ingest <영상ID> 대본.srt                          # 교수님 설명 대본 (있을 때)
```
영상 ID는 SNOWBOARD 영상 주소 `cmaker.sookmyung.ac.kr/em/<영상ID>`의 마지막 부분이다.
다른 사람이 자기 PC에서 써 보게 할 때: `start-demo.bat`을 더블클릭하면 서버와 Cloudflare 터널이 같이 켜지고 서버 주소와 교수자 코드가 나온다(`cloudflared.exe`를 `camp/cloudflared/`에 둔다). 상대에게는 `python -X utf8 -m tools.make_extension_zip`으로 만든 묶음(`output/snowmate-extension.zip`)을 한 번만 준다: 풀어서 `SNOWMATE/extension`을 크롬에 로드하고 팝업에 주소를 붙여 넣는다. 그 뒤 수정이 생기면 main에 올리기만 하면 되고, 상대는 `SNOWMATE/업데이트.bat`을 두 번 누른다(GitHub main에서 확장만 받아 덮어쓰고, 확장이 30초 안에 스스로 다시 불러온다). 묶음을 만들기 전에 `.env`에 `TEAMMATE_GITHUB_TOKEN`(이 저장소만 읽는 키)을 넣는다. 터널 주소는 `start-demo.bat`이 저장소의 `tunnel` 브랜치에 올리고 팀원 확장이 1분 안에 스스로 따라가므로 보내지 않아도 된다.
크롬 `chrome://extensions` → 개발자 모드 → **압축해제된 확장 프로그램을 로드** → `extension/` 선택.

- 학생 화면: 영상을 재생하면 오른쪽에 마스코트 버튼이 뜬다. 누르면 질문창.
- 교수자 화면: 툴바의 SNOW:MATE 팝업에서 「교수자」를 고르고 접근 코드를 넣으면 강의 페이지에 「학생 이해 피드백」 메뉴가 생긴다. (시연용 전환 `F9`)
- 개발 모드(`SNOWMATE_DEV=1`)는 제출용 서버에서 끈다.

테스트: `python -m pytest -q tests` (API 키 없이 돈다)

측정과 도구 (키가 필요한 것은 `DEV_GATEWAY_API_KEY`로 돈다, 결과의 해석은 `docs/facts.md`):
- `eval/`: 답변·검색·질문 갈래·교차 검증 등 측정 스크립트 (`python -X utf8 -m eval.course_eval` 등)
- `tools/`: 영상 받아쓰기(`prepare_lecture`), 설치용 ZIP(`make_extension_zip`), 사용량(`usage_report`), 화면 E2E(`ext_e2e`)

> 상태: 기능(R1~R19, 취소한 R10·R12 제외) 구현 완료, 사용자 피드백 반영과 팀원 PC 시험 중. 순서는 [계획](docs/plan.md)의 「지금 순서」.

## 문서
| 문서 | 내용 |
|---|---|
| [계획](docs/plan.md) | **지금 순서**, 작업 현황, 남은 일, 결정 로그, 위험 |
| [PRD](docs/prd.md) | 목표, 제약, 요구사항, 성공 기준, 미확인 사항 |
| [명세](docs/spec.md) | 데이터, API, 규칙, 구현됨/예정 |
| [결정 기록](docs/decisions) | 갈림길마다 선택과 이유 (ADR) |
| [사실 기록](docs/facts.md) | 직접 확인한 사실만 (날짜, 방법) |

## 개발 규칙
[CLAUDE.md](CLAUDE.md)를 따른다. 커밋은 Conventional Commits, 브랜치는 `main` + 작업 브랜치.
