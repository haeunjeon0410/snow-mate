<p align="center">
  <img src="docs/images/cover.jpg" alt="SNOW:MATE" width="100%">
</p>

<p align="center">
  <b>강의 영상의 막힌 자리에서 바로 묻고, 그 질문이 교수자의 강의 개선으로 이어지는 AI 학습 조교</b><br>
  숙명여자대학교 2026 SNOWCHAT AI 서비스 경진대회 <b>대상</b> · 팀 원투펀치
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Chrome-MV3%20Extension-2b6fe0?logo=googlechrome&logoColor=white" alt="Chrome MV3">
  <img src="https://img.shields.io/badge/FastAPI-Python%203.12-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/SNOWCHAT-AI%20Gateway-1d4ed8" alt="SNOWCHAT AI Gateway">
</p>

<br>

| 교수자 설명과 맞은 답 | 답이 나오기 시작 | 심어 둔 틀린 숫자·용어 삭제 | 뜻만 바꾼 틀린 답 검출 | 정상 답을 잘못 의심 |
|:---:|:---:|:---:|:---:|:---:|
| **96 / 98** | **1.1초** | **33 / 33** | **74 / 86** | **0 / 98** |

<sub>실제 강의 2과목으로 잰 값입니다. 재는 방법과 한계는 <a href="#얼마나-믿을-수-있나">아래</a>에 있습니다.</sub>

<br>

## 왜 만들었나

재학생 41명에게 물었더니 **92.7%가 교수님께 질문하기를 포기한 적이 있다**고 답했습니다. 대신 범용 AI를 쓰지만, 강의자료를 매번 첨부하고 상황을 설명해야 합니다. 질문이 밖으로 나가니 교수자는 학생이 어디서 막히는지 알 수 없습니다.

SNOW:MATE는 SNOWBOARD 화면 위에서 동작하는 크롬 확장 프로그램입니다. 학생은 보던 장면에서 바로 묻고, 이름 없이 모인 질문은 교수자의 리포트와 보충 자료를 거쳐 다시 학생에게 돌아갑니다.

<p align="center"><img src="docs/images/loop.png" alt="학습 피드백 순환" width="100%"></p>

<br>

## 주요 기능

### 학생: 막힌 장면에서 바로 질문

영상 위의 마스코트를 누르면 질문창이 열립니다. “지금 화면 이해 안 돼”만 보내도 그 시점의 교수님 설명과 강의자료로 답합니다. 챕터와 검색으로 원하는 구간에 바로 가고, 다음 강의를 열면 지난 강의의 보충 자료부터 안내합니다.

<p align="center"><img src="docs/images/student-player.jpg" alt="영상 속 질문과 챕터" width="80%"></p>

답에는 근거가 붙습니다. 근거를 누르면 그 장면이나 강의자료 쪽으로 가고, 더 쉽게·더 자세히·예시로 이어 물을 수 있습니다.

<p align="center"><img src="docs/images/student-answer.jpg" alt="근거와 함께 답변" width="65%"></p>

### 학생: 영상이 끝난 뒤의 복습

강의 밖 질문은 따로 표시하고 Q&A 게시글 초안을 써 줍니다. 저장한 질문, 단원 정리, 보충 자료는 강의별로 모입니다.

<p align="center"><img src="docs/images/student-review.jpg" alt="Q&A 연결, 내 학습 기록, 단원 정리" width="100%"></p>

### 교수자: 질문 리포트와 보충 자료

질문이 몰린 구간과 많이 나온 주제를 주간·학기말 리포트로 봅니다. 주제를 고르면 강의자료 모양 그대로 보충 자료 초안이 만들어지고, 교수자는 고쳐서 올립니다.

<p align="center"><img src="docs/images/prof-report.jpg" alt="학생 질문 리포트와 보충 자료 초안" width="100%"></p>

이 밖에 강의실 홈에서 공지·강의계획서를 근거로 시험 일정과 평가 기준을 묻는 챗봇이 있습니다.

<sub>화면 속 질문 기록은 시연용 가상 데이터입니다.</sub>

<br>

## 어떻게 답하나

모델이 틀릴 수 있다는 전제에서 일을 나눴습니다. 근거를 찾고 숫자를 세는 일은 코드가 하고, 모델은 글을 쓰고 이름을 붙입니다. 모델이 쓴 답은 규칙과 다른 계열 모델로 다시 확인합니다.

<p align="center"><img src="docs/images/verify.jpg" alt="근거 찾기와 세 단계 검증" width="100%"></p>

- **근거 찾기**: 질문한 시점의 대목은 항상 넣고, 앞뒤 5분에서 3개, 영상 전체에서 2개, 강의자료에서 뜻이 가까운 5쪽을 골라 모델에 줍니다.
- **검증**: 근거에 없는 숫자·영어 용어가 든 문장은 코드가 지웁니다. 답한 뒤에는 다른 계열 모델이 근거와 대조하고, 의심하면 또 다른 모델이 한 번 더 봅니다. 둘 다 의심한 답만 교수자의 「확인 필요」에 올라갑니다.
- **질문 묶기**: 임베딩으로 잘게 묶은 뒤 모델이 합쳐 이름을 붙입니다. 리포트의 건수와 비율은 모두 코드가 셉니다.
- **개인정보**: 질문은 이름 없이 저장하고, 강의 대본의 학생 이름과 학번 모양 숫자를 가립니다.

<br>

## 얼마나 믿을 수 있나

재무회계와 알고리즘, 실제 강의 두 과목으로 쟀습니다.

| 항목 | 결과 | 어떻게 쟀나 |
|---|---|---|
| 교수자 설명과 맞은 답 | **96 / 98** | 같은 질문 98개를 세 방식에 물음. 과목 이름만 준 AI 42, 강의안만 준 AI 59 |
| 틀린 숫자·용어 삭제 (규칙) | **33 / 33** | 실제 답에 틀린 숫자·용어를 하나씩 심음 |
| 뜻만 바꾼 틀린 답 검출 (모델 둘) | **74 / 86** | 한 문장의 사실을 한글로만 뒤바꿈 |
| 정상 답을 잘못 의심 | **0 / 98** | 손대지 않은 답 98개 |
| 답이 나오기 시작할 때까지 | **1.1초** | 강의 질문 20개의 중앙값, 입력하는 동안 미리 준비한 경우 (준비 없이 2.1초) |
| 74분 강의 준비 | **약 2분 8초** | 받아쓰기·보정·임베딩, 강의 하나 1회 |
| AI 사용료 | **학생 1명 한 달 약 63원** | 100명 과목, 1명 월 질문 20건·새 강의 월 10시간 가정, 서버비 별도 |

한계도 같이 적습니다. 질문 만들기와 채점에 AI를 썼고 대부분 1회 측정입니다. 뜻만 바꾼 틀린 답은 86개 중 12개를 놓쳤습니다. 실제 수업에는 아직 쓰지 않았습니다. 측정 스크립트는 [`eval/`](eval), 날짜와 방법이 붙은 기록은 [사실 기록](docs/facts.md)에 있습니다.

<br>

## 시스템 아키텍처

<p align="center"><img src="docs/images/arch.png" alt="시스템 아키텍처" width="100%"></p>

SNOWBOARD를 직접 읽는 부분과 답변·리포트를 나눠, 학교 화면이 바뀌어도 고칠 곳이 좁습니다. 모델은 모두 SNOWCHAT AI Gateway로 부릅니다: 받아쓰기 `stt-async-v5`, 임베딩 `gemini-embedding-2`, 답변 `gpt-6-luna`, 검증 `gemini-3.1-flash-lite`·`grok-4-1-fast`, 개인정보 탐지 `/guard`.

<br>

## 실행

```bash
pip install -r requirements.txt
cp .env.example .env      # GATEWAY_API_KEY(SNOWCHAT API 키), INSTRUCTOR_KEY(교수자 접근 코드)
python -m uvicorn server.main:app --host 127.0.0.1 --port 8790
```

1. 크롬 `chrome://extensions` → 개발자 모드 → **압축해제된 확장 프로그램을 로드** → `extension/`
2. 툴바의 SNOW:MATE 팝업에서 서버 주소를 확인하고, 교수자 화면은 접근 코드를 넣어 엽니다.

Windows에서는 `start-server.bat`으로 켤 수 있습니다. 테스트는 `python -m pytest -q tests`로 API 키 없이 돕니다. Python 3.12에서 개발했습니다.

<details>
<summary>다른 PC에서 써 보게 하기</summary>

- `start-demo.bat`: 서버와 Cloudflare 터널을 함께 켜고 서버 주소와 교수자 코드를 보여 줍니다.
- `python -X utf8 -m tools.make_extension_zip`: 확장과 서버를 담은 설치용 묶음을 만듭니다. 받는 쪽은 `서버켜기.bat`으로 자기 PC에서 서버를 켜고 `extension` 폴더를 크롬에 로드합니다. 교수자 접근 코드가 들어 있으니 팀 밖으로 전달하지 않고, API 키는 따로 전달합니다.
- `--demo <강좌 번호>`를 붙이면 그 강좌를 시연 시작 상태로 넣은 묶음이 됩니다.
- 강의자료를 직접 넣을 때: `python -m server.ingest <영상ID> 강의자료.pdf --title "11주차 강의자료"`
</details>

<br>

## 문서

| 문서 | 내용 |
|---|---|
| [PRD](docs/prd.md) | 목표, 요구사항, 성공 기준 |
| [명세](docs/spec.md) | 코드 지도, 어기면 안 되는 규칙, 한계 |
| [결정 기록](docs/decisions) | 갈림길마다 선택과 이유 (ADR 68개) |
| [사실 기록](docs/facts.md) | 직접 확인한 사실 (날짜, 방법) |
| [계획](docs/plan.md) | 작업 순서와 결정 로그 |

<br>

## 팀 원투펀치

| 기획 | 개발 |
|:---:|:---:|
| 노민주 · 경영학부 | 전하은 · 컴퓨터과학과 |
