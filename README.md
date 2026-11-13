# SNOW:MATE

강의 영상의 막힌 자리에서 그 장면을 아는 AI에게 묻고, 그 질문이 모여 교수자의 강의 개선 단서가 되는 서비스.
숙명여자대학교 2026 SNOWCHAT AI 서비스 경진대회 출품작 (팀 원투펀치).

## 실행 (MVP)
```bash
pip install -r requirements.txt
cp .env.example .env        # GATEWAY_API_KEY에 SNOWCHAT API 키를 넣는다
python -m server.ingest <영상ID> 제6장.pdf --title "뇌질환 제6장"     # 강의자료(PDF)
python -m server.ingest <영상ID> 대본.srt                          # 교수님 설명 대본 (있을 때)
python -m uvicorn server.main:app --port 8790
```
영상 ID는 SNOWBOARD 영상 주소 `cmaker.sookmyung.ac.kr/em/<영상ID>`의 마지막 부분이다.
크롬 `chrome://extensions` → 개발자 모드 → **압축해제된 확장 프로그램을 로드** → `extension/` 선택.
SNOWBOARD 강의 영상을 열면 오른쪽 위에 `?` 버튼이 뜬다.

테스트: `python -m pytest -q tests` (API 키 없이 돈다)
