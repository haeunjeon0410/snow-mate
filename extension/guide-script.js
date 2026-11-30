// 시연자 도우미의 대본 (guide.js가 읽는다): 재무회계(88240) 강의 업로드 → 11주차(1) 질문 → 리포트·보충 자료 → 11주차(2) 복습 → 반응 확인 순서와 질문 템플릿.
// 시연하는 사람만 쓴다. 툴바의 「시연 도우미」를 켰을 때만 쓰이고, 학생·교수자 화면 코드는 이 파일을 모른다 (plan.md 결정 로그 11/28).
// steps: say = Ctrl을 누르고 있을 때 보이는 할 일 한 줄. at = 다음에 누를 곳 {sel, text(글자가 들어 있는 것만)}: 그 자리에 작은 점이 찍히고, 누르면 다음 단계로 넘어간다.
//        on: "send" = 질문을 보내면 넘어간다, "F9" = F9를 누르면 넘어간다. at도 on도 없으면 Ctrl+→로 넘긴다.
// templates: 빈 입력칸에서 F2를 누를 때마다 차례로 입력되는 질문. 키는 그 자리 (강좌 홈은 course-<강좌 번호>, 영상은 영상 번호, 검색칸은 search:<영상 번호>).
// 템플릿 질문의 실제 답은 eval/demo_script_check.py로 확인한다 (facts F149).
(() => {
  const L1 = "6af3309a33897", L2 = "6af5b81c49085";            // 11주차(1) 리스 기본 개념, 11주차(2) 고정리스료 계산과 이용자 회계처리
  const LINK = "li.modtype_xncommons:not([data-sm-saved]) a.aalink";          // 교수자 단계에서 올린 항목(「… 11주차(1) 콘텐츠메이커」)은 뺀다: 이름에 같은 주차가 들어 있어 점이 체크 표시가 있는 원래 강의가 아니라 그 항목에 찍혔다 (실제 SNOWBOARD, 12/01)
  const SEND = { on: "send" }, F9 = { on: "F9" };
  window.SnowmateGuideScript = {
    templates: {
      "course-88240": ["기말고사 언제고 범위가 어디까지예요?"],
      [`search:${L1}`]: ["고정 리스료"],
      [L1]: ["여기 이해가 안 돼요", "내재이자율이 뭐예요?", "시장금리 변동이 큰 계약은 내재이자율을 어떻게 산정하나요?"],
    },
    steps: [
      { who: "교수", say: "F9 → 교수자 화면", ...F9 },
      { who: "교수", say: "+ 자료·활동 추가", at: { sel: '.snowmate-fab[title="자료·활동 추가"]' } },
      { who: "교수", say: "강의자료 → 콘텐츠메이커 → 11주차 → 「선택」 → MP4 동영상" },
      { who: "교수", say: "「저작도구 콘텐츠 업로드」 → MP4 고르기", at: { sel: "button.btn.primary.big", text: "저작도구 콘텐츠 업로드" } },
      { who: "교수", say: "동의 체크", at: { sel: "#consent" } },
      { who: "교수", say: "「완료」 → 진행 화면 보여 주기", at: { sel: "button.btn.primary", text: "완료" } },
      { who: "학생", say: "F9 → 학생 화면", ...F9 },
      { who: "학생", say: "강의실 홈 마스코트", at: { sel: "#snowmate-home-btn" } },
      { who: "학생", say: "F2 → 기말고사 질문 보내기", ...SEND },
      { who: "학생", say: "공지 칩 보여 주고 질문창 닫기", at: { sel: "#close" } },
      { who: "학생", say: "체크 표시 가리키고 11주차(1) 열기", at: { sel: LINK, text: "11주차(1)" } },
      { who: "학생", say: "재생 → 챕터 이름 단추", at: { sel: ".snowmate-chapter" } },
      { who: "학생", say: "검색칸 F2 → 「고정 리스료」, 61분 결과 누르기", at: { sel: "button.row-item" } },
      { who: "학생", say: "빼꼼눈송이", at: { sel: ".snowmate-btn" } },
      { who: "학생", say: "F2 → 「여기 이해가 안 돼요」 보내기", ...SEND },
      { who: "학생", say: "F2 → 「내재이자율이 뭐예요?」 보내기", ...SEND },
      { who: "학생", say: "근거 칩 누르기", at: { sel: ".chip-slide, .chip-doc" } },
      { who: "학생", say: "「예시로」", at: { sel: "button.follow", text: "예시로" } },
      { who: "학생", say: "답 북마크", at: { sel: 'button.tool[aria-label="북마크"]' } },
      { who: "학생", say: "F2 → 강의 밖 질문 보내기", ...SEND },
      { who: "학생", say: "「Q&A 게시판에 남겨 보세요」", at: { sel: ".outside-ask button, .outside-ask a" } },
      { who: "학생", say: "Q&A 글 확인하고 탭 닫기 (등록은 안 함)" },
      { who: "학생", say: "질문창 닫기 → 영상 끝으로 → 「단원 정리」", at: { sel: "button.end-btn", text: "단원 정리" } },
      { who: "학생", say: "단원 정리 북마크", at: { sel: 'button.bm[aria-label="북마크"]' } },
      { who: "교수", say: "F9 → 교수자 화면", ...F9 },
      { who: "교수", say: "「학생 질문 리포트」", at: { sel: "#snowmate-entry" } },
      { who: "교수", say: "강의 선택: 11주차(1)", at: { sel: "select.select" } },
      { who: "교수", say: "구간 그래프 60~75분 가리키기" },
      { who: "교수", say: "많이 나온 주제 하나 누르기", at: { sel: "button.trow" } },
      { who: "교수", say: "이번 주 리포트 훑고 「PDF 저장」", at: { sel: "button.btn", text: "PDF 저장" } },
      { who: "교수", say: "보충 자료 「고치기」", at: { sel: "button.btn", text: "고치기" } },
      { who: "교수", say: "표 칸 하나 고치고 「다시 업로드」", at: { sel: "button.btn.primary", text: "업로드" } },
      { who: "학생", say: "F9 → 학생 화면", ...F9 },
      { who: "학생", say: "11주차(2) 옆 「보충」 보여 주고 열기", at: { sel: LINK, text: "11주차(2)" } },
      { who: "학생", say: "재생 → 「지난 강의 보충 자료가 올라왔어요!」 → 「복습하기」", at: { sel: "button.end-btn", text: "복습하기" } },
      { who: "학생", say: "보충 자료 북마크", at: { sel: 'button.sp-act[aria-label="북마크"]' } },
      { who: "학생", say: "강좌 화면 「내 학습 기록」", at: { sel: "#snowmate-mylog-entry" } },
      { who: "교수", say: "F9 → 교수자 화면", ...F9 },
      { who: "교수", say: "「학생 질문 리포트」", at: { sel: "#snowmate-entry" } },
      { who: "교수", say: "11주차(1) 보충 자료 「분석 보기」", at: { sel: "button.btn", text: "분석 보기" } },
      { who: "교수", say: "강의 선택: 학기 전체", at: { sel: "select.select" } },
      { who: "교수", say: "학기말 리포트 훑기 → 끝" },
    ],
  };
})();
