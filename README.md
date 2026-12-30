<p align="center">
  <img src="docs/images/cover.jpg" alt="SNOW:MATE" width="100%">
</p>

<p align="center">
  <b>강의 영상의 막힌 자리에서 바로 묻고, 그 질문이 교수자의 강의 개선으로 이어지는 AI 학습 조교</b><br>
  숙명여자대학교 2026 SNOWCHAT AI 서비스 경진대회 <b>대상</b> · 팀 원투펀치
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Chrome-MV3%20Extension-2b6fe0?logo=googlechrome&logoColor=white" alt="Chrome MV3">
  <img src="https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/SNOWCHAT-AI%20Gateway-1d4ed8" alt="SNOWCHAT AI Gateway">
</p>

<br>

## 프로젝트 소개

재학생 41명에게 물었더니 **92.7%가 교수님께 질문하기를 포기한 적이 있다**고 답했습니다. 대신 범용 AI를 쓰지만 강의자료를 매번 첨부해야 하고, 교수자는 학생이 어디서 막히는지 알 수 없습니다.

SNOW:MATE는 학교 LMS인 SNOWBOARD 위에서 바로 동작하는 크롬 확장 프로그램입니다. 학생은 보던 장면에서 바로 묻고, 이름 없이 모인 질문은 교수자의 리포트와 보충 자료를 거쳐 다시 학생에게 돌아갑니다.

<p align="center"><img src="docs/images/loop.png" alt="학습 피드백 순환" width="100%"></p>

<br>

## 주요 기능

### 1. 막힌 장면에서 바로 질문
“지금 화면 이해 안 돼”만 보내도 그 시점의 교수님 설명과 강의자료로 답합니다. 챕터와 검색으로 원하는 구간에 바로 갑니다.

<p align="center"><img src="docs/images/student-player.jpg" alt="영상 속 질문과 챕터" width="80%"></p>

<br>

### 2. 근거와 함께 답변
근거를 누르면 그 장면이나 강의자료 쪽으로 가고, 더 쉽게·더 자세히·예시로 이어 물을 수 있습니다.

<p align="center"><img src="docs/images/student-answer.jpg" alt="근거와 함께 답변" width="65%"></p>

<br>

### 3. 복습
강의 밖 질문은 Q&A 게시글 초안으로 이어 주고, 저장한 질문·단원 정리·보충 자료를 강의별로 모아 줍니다.

<p align="center"><img src="docs/images/student-review.jpg" alt="Q&A 연결, 내 학습 기록, 단원 정리" width="100%"></p>

<br>

### 4. 교수자 리포트와 보충 자료
질문이 몰린 구간과 주제를 리포트로 보고, AI가 강의자료 모양 그대로 만든 보충 자료 초안을 고쳐서 올립니다.

<p align="center"><img src="docs/images/prof-report.jpg" alt="학생 질문 리포트와 보충 자료 초안" width="100%"></p>

<br>

<sub>화면 속 질문 기록은 시연용 가상 데이터입니다.</sub>

<br>

## 답변과 검증

질문한 시점을 기준으로 근거를 찾아 답하고, 규칙과 다른 계열 모델 둘로 다시 확인합니다.

<p align="center"><img src="docs/images/verify.jpg" alt="근거 찾기와 세 단계 검증" width="100%"></p>

| 교수자 설명과 맞은 답 | 답이 나오기 시작 | 틀린 숫자·용어 삭제 | 뜻만 바꾼 틀린 답 검출 | 정상 답을 잘못 의심 |
|:---:|:---:|:---:|:---:|:---:|
| **96 / 98** | **1.1초** | **33 / 33** | **74 / 86** | **0 / 98** |

<sub>실제 강의 2과목의 질문 98개, 1회 측정. 질문 만들기와 채점에 AI를 썼고, 실제 수업에는 아직 쓰지 않았습니다.</sub>

<br>

## 기술 스택

<p align="center"><img src="docs/images/arch.png" alt="시스템 아키텍처" width="100%"></p>

| 영역 | 사용 기술 |
| --- | --- |
| 확장 프로그램 | Chrome MV3 · JavaScript · Shadow DOM |
| 서버 | Python · FastAPI · SQLite |
| AI | SNOWCHAT AI Gateway (받아쓰기 · 임베딩 · 답변 · 교차 검증 · 개인정보 탐지) |

<br>

## 팀 원투펀치

| 기획 | 개발 |
|:---:|:---:|
| 노민주 | 전하은 |
