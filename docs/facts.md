# 01. 확인된 사실 (직접 확인한 것만)

형식: 사실 / 확인 방법 / 날짜. 추측은 여기 쓰지 않는다 -> `prd.md` 5장.

## SNOWBOARD 구조 (2026-11-13, 로그인한 크롬에서 개발자 도구 수준 조회, 영상 재생 안 함)
| # | 사실 | 확인 방법 |
|---|---|---|
| F1 | SNOWBOARD는 Moodle 기반에 Coursemos 테마다 (`course/view.php?id=`, `mod/xncommons`, `mod/ubboard`, 본문 클래스 `coursemos-layout`). | 페이지 URL, 링크, body class |
| F2 | 강의 영상 페이지는 `mod/xncommons/viewer.php?id=<활동ID>`이고, 영상은 그 안의 **cross-origin iframe** `cmaker.sookmyung.ac.kr/em/<콘텐츠ID>`에서 재생된다. 따라서 SNOWBOARD 도메인의 스크립트는 영상 요소에 접근할 수 없다. | iframe src, `contentDocument === null` |
| F3 | 플레이어는 Coursemos UniPlayer(video.js + hls.js). 전역 `uniPlayer`, `uniPlayerConfig`, `docPlayerObj`가 있다. | 전역 객체 열거 |
| F4 | 영상은 progressive mp4(CDN), 예시 콘텐츠(뇌질환 제6장) 길이 5971초, 최종 수정 2024-07-24. | `uniPlayerConfig._contentPlayingInfoData`, 메타데이터 |
| F5 | 스토리 메타에는 `slide_list.xml`, `caption_list.xml`, `event_list.xml`, `note.xml` 이름이 있고 `useSyncDocEvent: true`이지만, **이 콘텐츠(뇌질환 제6장)에서는 `caption_list.xml`, `chapter.xml`, `media_script_list.xml` 요청이 모두 404였다**(플레이어 자신의 요청 포함). 플레이어 객체의 슬라이드·자막·챕터·이벤트 목록도 재생 후 비어 있었다. 즉 자막, 챕터, 대본이 없다. | 재생 후 리소스 타이밍 상태 코드, 플레이어 객체 (2026-11-13) |
| F5a | 구성은 `video2`: 메인 mp4 + `media_files/sub.mp4`(CDN)와 썸네일 1장(`web_files/slides/thumbnails/big_thumbnail.jpg`, 600x337 단일 이미지). 구조화된 슬라이드 텍스트는 확인되지 않았다. 슬라이드는 영상 화면 안에 들어 있는 것으로 보인다. | 리소스 타이밍, 이미지 크기 |
| F6 | `cmaker.../em/<ID>` 주소는 로그인 없이 열렸다 (플레이어 로드 확인). | 직접 이동 |
| F7 | 진도 체크 기간이 끝난 영상은 시청해도 진도·출석이 바뀌지 않는다고 플레이어가 안내한다. | 화면 문구 |

## 이전 작품 (our-snowboard, 같은 작성자)
| # | 사실 | 확인 방법 |
|---|---|---|
| F8 | MV3 확장(`host_permissions: snowboard.sookmyung.ac.kr`, `localhost:8790`) + FastAPI 서버 + 학교 AI 게이트웨이(`BAZE API Gateway`) 구조로 상을 받았다. 키 없이 도는 `/mock` 페이지, Langfuse 호출 기록, 정답 대조 평가(`eval/`)를 갖췄다. | 레포 코드와 README 열람 |
| F9 | 발표는 부스/무대에서 개인 컴퓨터(localhost)로 시연한 방식이었다 (본인 진술). | 본인 확인 |

## SNOWCHAT (FactChat/BAZE) 조사 (2026-11-13, 로그인한 계정으로 열람, 키는 열지 않음)
| # | 사실 | 확인 방법 |
|---|---|---|
| F10 | SNOWCHAT은 `sookmyung.factchat.bot` (Mindlogic BAZE). 메뉴: 새 채팅, 바이브 코딩, 스튜디오, 스토어, 프로젝트, API Gateway. | 대시보드 |
| F11 | API Gateway Base URL `https://factchat-cloud.mindlogic.ai/v1/gateway`, API 키로 호출. 호출 가능 모델 135개 (채팅 63, 임베딩 6, 리랭크 1, 의사결정 3, 오디오 10, 실시간 4 등). 요청당 추가 크레딧은 없고 모델별 토큰 단가. | API Gateway 모델·요금 탭 |
| F12 | 채팅 모델에 Claude(sonnet-5-5, opus-5-5, haiku-5-5 등), GPT, Gemini 계열이 있다. | 모델 탭 |
| F13 | 임베딩(`/embeddings`, text-embedding-3-small/large, gemini-embedding-2 등), 리랭크(`/rerank`, qwen3-rerank), 판정(`/decisions`, jev, gpt-6-luna-decisions), STT(`/audio/transcriptions`, Soniox)가 모두 API로 열려 있다. | 모델 탭, 개발자 문서 |
| F14 | `/guard`: 개인정보 탐지·마스킹(전화, 이메일, 주민번호, 카드, 여권 등 8종), 텍스트 전용, 1회 최대 100개·항목당 2만자. | 개발자 문서 reference/guard |
| F15 | 스튜디오 챗봇(시스템 프롬프트 + 지식 문서 검색 + 도구)은 `POST /chatbots/{id}/chat/completions`로 호출된다. 챗봇별 API 접근 스위치가 필요하고, 세션·대화 기록은 저장하지 않으며, 대화 맥락은 호출자가 매번 보낸다. 지식 문서는 최대 100개. | 개발자 문서 reference/chatbot-chat, 제품 소개 |
| F16 | 개발자 문서는 `docs.mindlogic.ai/docs/general/api-gateway/reference/<이름>.md`로 마크다운 열람 가능. 학교 문서 경로는 `/docs/sookmyung/...`. | 직접 접근 |
| F17 | 이전 작품이 쓴 `GATEWAY_BASE_URL`(`factchat-cloud.mindlogic.ai/v1/gateway`)은 같은 게이트웨이다. | our-snowboard `.env.example` |

미확인: 다른 강의에도 자막·슬라이드 데이터가 없는지(1개 강의만 확인), 스토어 등록 절차와 요건, 이 계정의 크레딧 잔액, 호출 한도(rate limit), 챗봇 API의 지식 문서 검색 품질, Soniox STT의 비용·길이 제한.

## 이전 예선 노션 조사에서 옮긴 것 (2026-10-08~12 조사, 노션 정리 전에 보존. 원문 재확인은 하지 않음)
| # | 사실 | 출처 |
|---|---|---|
| F18 | 대회 규정상 **최종 평가 때 SNOWCHAT 스토어에서 실제 이용·시연이 가능한 서비스**여야 한다. 직접 코딩은 필수가 아니다. 현재 공고에도 "스토어 등록·테스트" 단계가 있다. **외부 웹앱·확장 프로그램 방식이 인정되는지는 미확인.** | 대회 공식 사이트 정리(노션), 현재 공고 일정표 |
| F19 | `/guard`는 학번·이름·주소를 탐지하지 못한다. 응답의 `entities`에 탐지된 **원문**이 들어 있어, 응답을 저장·로그하면 개인정보를 저장하게 된다. 마스킹은 복원되지 않는다. 요청 본문은 서버에 저장되지 않는다. | API Gateway 문서 정리 |
| F20 | 한도: 회원당 60초에 120건, 요청 본문 최대 25MB, 스튜디오 챗봇 API는 분당 30건. 월 크레딧은 당시 화면 기준 2,953(11/1 초기화), 예선 진출팀은 1인당 20,000 추가. | API Gateway 문서·계정 화면 정리 |
| F21 | `/decisions`: 질문 유형은 예/아니오, 선택지, **순서형 점수(2~10단계, 확신도 confidence 반환)**. 요청당 질문 최대 32개, 입력 약 32,000토큰, 입력에만 과금, 스트리밍 없음. | API Gateway 문서 정리 |
| F22 | 일정 변경: 접수 시점 공지는 개발 11/4~12/4, 2차 제출 12/4~12/7, 심사 12/8~12/17, 본선 발표 12/18, 본선 12/23. 현재 공고는 개발 11/12~12/15, 제출 12/15~16, 심사 12/17~22, 발표 12/23, **본선 12/29**. 참가신청서 PDF의 간트는 옛 일정 기준이다. | 이전 노션 vs 2026-11-13 공고 |
| F23 | 스토어 현황(2026-10-11): 등록 챗봇 약 70개 중 최근 30일 대화가 있던 것은 12개, 1위가 월 39건. 실사용 자체가 드물어서 사용량과 평점이 증거가 된다. | 스토어 랭킹 화면 정리 |

## SNOWBOARD 강의자료와 플레이어 (2026-11-13, 로그인한 계정으로 열람. 파일은 저장하지 않음)
| # | 사실 | 확인 방법 |
|---|---|---|
| F24 | 강의 페이지(현대인의뇌질환)에 챕터별 「제N장 강의자료 파일」이 있고, **PDF로 학생이 바로 받을 수 있다.** 제6장은 24쪽, 2.6MB, 글꼴 12개와 글자 변환표가 있어 글자 추출이 가능해 보이고 그림 28개가 섞여 있다. 글자 추출 품질은 아직 확인하지 못했다. | 강의 페이지 링크, PDF 응답 헤더와 구조 |
| F25 | 영상 플레이어(cmaker)에는 **다운로드 기능이 없고**, 최대 2배속이며 건너뛰기 제한 설정(`seekLimited`)이 켜져 있다. 그래도 스크립트로는 앞(600초)과 뒤(20초) 이동이 모두 됐다. 영상은 `main.mp4`와 `sub.mp4` 두 개가 같은 시간축으로 재생되고, 영상 id는 주소 `/em/<id>`, 재생 시점은 `video.currentTime`으로 읽힌다. | 플레이어 설정 객체, 실제 재생에서 시험 |
| F26 | https 페이지에서 `http://localhost` 로 직접 보내는 요청은 멈춘다(브라우저 제한). 확장 프로그램은 background에서 호출해야 한다. | 실제 cmaker 페이지에서 시험 |
| F27 | 강의 페이지는 **주차(섹션)마다 영상과 강의자료가 한 묶음**이다 (예: 2주차 = `제2장 강의자료 파일` + `뇌질환 제2장 콘텐츠메이커`). 4주차처럼 영상이 둘인 주차도 있다. 왼쪽 메뉴(강의실 홈, 강의정보, 성적/출석관리, 수강생 알림, 강좌 관리 등)와 본문(`#page-content`)이 있어 확장 프로그램이 메뉴 항목을 더하고 본문에 화면을 그릴 수 있다. 교수자 화면은 확인하지 못했다. | 강의 페이지 구조 조회 (현대인의뇌질환 1개 강의) |
| F28 | 모델 단가(2026-10-27 기준, 크레딧/1K 토큰, 입력/출력): Claude Haiku 5.5와 GPT-6 Luna 0.1/0.5(가장 쌈), Gemma 4 0.13/0.38, Qwen 3.8 Flash·GLM-5.3-Flash 0.15/0.5, Claude Sonnet 5.5 2/10, Claude Opus 5.5 4/20, Claude Fable 5.2 8/40. 질문 1건은 입력 약 1.5K·출력 약 0.2K 토큰이라 가장 싼 모델 기준 약 0.25크레딧으로 어림한다(측정 전). | 공식 문서 「모델별 크레딧 단가」 |
| F29 | 플레이어(cmaker)의 현재 시간은 `.vc-pctrl-curr-time`, 멈춤/재생 버튼은 `.vc-pctrl-play-pause-btn`(재생 중이면 `vc-pctrl-on-playing` 클래스)이다. 화면 시계와 영상 요소의 시간은 0.1초 안으로 일치한다(`20:02` ↔ 1202.36초). 영상 요소를 직접 멈추면 플레이어는 "재생 중"으로 남고 시계도 계속 간다. 영상 요소는 여러 개라 첫 번째가 재생 전 쌍둥이일 수 있다. | 실제 플레이어에서 시험 (11/13) |
| F30 | 강의자료 PDF(제6장) 글자 추출: 24쪽 중 17쪽에 글자가 있고 7쪽(6, 9, 11, 12, 16, 20, 24)은 그림이라 글자가 없다. **한글 띄어쓰기가 사라져 있다**(`불안장애(anxiety disorder)에대한이해`). 강의자료에는 `코르티솔`이 없고 영상 화면에는 `코티졸`로 적혀 있어, 학생 용어와 강의 용어가 다르면 검색이 실패한다(질문 3개 중 1개). 시상하부·편도체 질문은 쪽수를 인용해 답했다. | PyMuPDF 추출, 실제 Gateway로 질문 4개 (11/13, 표본 작음) |
