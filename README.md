<p align="center">
  <img src="docs/images/cover.jpg" alt="SNOW:MATE" width="100%">
</p>

<p align="center">
  <b>강의 영상의 막힌 자리에서 바로 묻고, 그 질문이 교수자의 강의 개선으로 이어지는 AI 학습 조교</b><br>
  숙명여자대학교 2026 SNOWCHAT AI 서비스 경진대회 출품작 · 팀 원투펀치
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Chrome-MV3%20Extension-2b6fe0?logo=googlechrome&logoColor=white" alt="Chrome MV3">
  <img src="https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/SNOWCHAT-AI%20Gateway-1d4ed8" alt="SNOWCHAT AI Gateway">
</p>

<br>

## 학습 피드백 순환

<p align="center"><img src="docs/images/loop.jpg" alt="학습 피드백 순환" width="90%"></p>

SNOWBOARD 화면 위에서 바로 동작하는 크롬 확장 프로그램입니다. 학생도 교수자도 새 사이트에 들어가지 않습니다.

1. **교수자**: 평소처럼 강의 영상을 올리고 동의에 체크하면, 강의 음성을 받아 적어 자막과 스크립트를 만들고 질문에 답할 준비를 합니다.
2. **학생**: 막힌 장면에서 바로 묻고, 교수님 설명과 강의자료를 근거로 답을 받습니다.
3. **교수자**: 이름 없이 모인 질문으로 어디서 막혔는지 보고, AI 초안으로 보충 자료를 만듭니다.
4. **학생**: 다음 강의에서 보충 자료로 복습합니다. 교수자는 그 반응을 다시 확인합니다.

<br>

## 학생

<table>
  <tr>
    <td width="50%"><img src="docs/images/student-ask.jpg" alt="영상 속 질문"></td>
    <td width="50%"><img src="docs/images/student-home.jpg" alt="강의실 홈 질문"></td>
  </tr>
  <tr>
    <td><b>영상 속 질문</b><br>지금 이 장면의 교수님 설명과 강의자료로 답하고, 근거를 누르면 그 시점·그 쪽으로 이동</td>
    <td><b>강의실 홈 질문</b><br>시험 일정·평가 비율 같은 운영 질문을 공지사항과 강의계획서로 답변</td>
  </tr>
  <tr>
    <td><img src="docs/images/student-review.jpg" alt="보충 자료 알림"></td>
    <td><img src="docs/images/student-summary.jpg" alt="단원 정리"></td>
  </tr>
  <tr>
    <td><b>보충 자료로 복습</b><br>다음 강의를 열면 지난 강의의 보충 자료를 먼저 안내</td>
    <td><b>단원 정리</b><br>강의가 끝나면 챕터별 핵심 개념과 교수님이 강조한 부분을 시험 공부용 노트로</td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/images/student-log.jpg" alt="내 학습 기록"></td>
  </tr>
  <tr>
    <td colspan="2"><b>내 학습 기록</b><br>저장한 답, 단원 정리, 보충 자료를 강의별로 한곳에</td>
  </tr>
</table>

<br>

## 교수자

<table>
  <tr>
    <td colspan="2"><img src="docs/images/prof-report.jpg" alt="학생 질문 리포트"></td>
  </tr>
  <tr>
    <td colspan="2"><b>학생 질문 리포트</b><br>질문이 몰린 구간, 많이 나온 주제와 실제 질문, 추가 설명 요청을 강의별로</td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/prof-supplement.jpg" alt="보충 자료"></td>
    <td width="50%"><img src="docs/images/prof-semester.jpg" alt="학기말 리포트"></td>
  </tr>
  <tr>
    <td><b>보충 자료</b><br>질문이 몰린 주제로 AI가 강의자료 모양 그대로 초안을 만들고, 교수자는 고쳐서 올리기만</td>
    <td><b>학기말 리포트</b><br>한 학기 동안 어디서 막혔는지 주차별·주제별로 정리</td>
  </tr>
</table>

<sub>화면 속 질문 기록은 시연용 가상 데이터입니다.</sub>

<br>

## 구조

```mermaid
flowchart LR
  A["SNOWBOARD 화면<br/>크롬 확장 (MV3)"] -- "질문 · 강의 영상 · 강의자료" --> B["SNOW:MATE 서버<br/>FastAPI · SQLite"]
  B -- "받아쓰기 · 임베딩 · 답변" --> C["SNOWCHAT AI Gateway"]
  B -- "답변 · 리포트 · 보충 자료" --> A
```

- 질문 기록은 이름 없이 저장하고, 강의 대본에서는 학생 이름과 학번 모양 숫자를 가립니다.
- 답은 그 강의의 교수님 설명과 강의자료만 근거로 하고, 근거에 없으면 강의 밖이라고 밝힙니다.

<br>

## 실행

```bash
pip install -r requirements.txt
cp .env.example .env      # GATEWAY_API_KEY(SNOWCHAT API 키), INSTRUCTOR_KEY(교수자 접근 코드)
python -m uvicorn server.main:app --host 127.0.0.1 --port 8790
```

1. 크롬 `chrome://extensions` → 개발자 모드 → **압축해제된 확장 프로그램을 로드** → `extension/`
2. 툴바의 SNOW:MATE 팝업에서 서버 주소를 확인하고, 교수자 화면은 접근 코드를 넣어 엽니다 (시연용 전환 `F9`).

Windows에서는 `start-server.bat`으로 켤 수 있습니다. 테스트는 `python -m pytest -q tests` (API 키 없이 돕니다).

<details>
<summary>다른 PC에서 써 보게 하기</summary>

- `start-demo.bat`: 서버와 Cloudflare 터널을 함께 켜고 서버 주소와 교수자 코드를 보여 줍니다 (`cloudflared.exe`는 레포 옆 `cloudflared/`, PATH, 또는 `CLOUDFLARED_PATH`).
- `python -X utf8 -m tools.make_extension_zip`으로 만든 `output/snowmate-extension.zip`을 한 번 전달합니다. 받는 쪽은 `SNOWMATE/extension`을 크롬에 로드합니다.
- 이후 변경은 main에 올리면 받는 쪽이 `SNOWMATE/업데이트.bat`으로 확장만 받아 덮어씁니다 (`.env`의 `TEAMMATE_GITHUB_TOKEN`, 이 저장소만 읽는 키).
- 강의자료를 직접 넣을 때: `python -m server.ingest <영상ID> 강의자료.pdf --title "11주차 강의자료"` (영상 ID는 `cmaker.sookmyung.ac.kr/em/<영상ID>`의 끝).
</details>

<details>
<summary>측정과 도구</summary>

- `eval/`: 답변·검색·질문 갈래 등 측정 스크립트. 결과와 해석은 [사실 기록](docs/facts.md)
- `tools/`: 영상 받아쓰기(`prepare_lecture`), 설치용 ZIP(`make_extension_zip`), 사용량(`usage_report`), 화면 E2E(`ext_e2e`)
</details>

<br>

## 문서

| 문서 | 내용 |
|---|---|
| [계획](docs/plan.md) | 지금 순서, 작업 현황, 결정 로그 |
| [PRD](docs/prd.md) | 목표, 요구사항, 성공 기준 |
| [명세](docs/spec.md) | 코드 지도, 어기면 안 되는 규칙, 한계 |
| [결정 기록](docs/decisions) | 갈림길마다 선택과 이유 (ADR) |
| [사실 기록](docs/facts.md) | 직접 확인한 사실 (날짜, 방법) |

개발 규칙은 [CLAUDE.md](CLAUDE.md)를 따릅니다.
