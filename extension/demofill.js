// 시연 모드에서만: 빈 입력 칸을 우클릭하면 그 자리의 준비한 질문을 채운다 (plan.md 12/25). 보내지는 않는다: 보내기는 평소처럼 누른다.
// 현장 시연에서 긴 질문을 치는 시간과 오타를 없애려는 것이고, 답은 그 자리에서 실제로 만들어진다.
// 12/03에 없앤 시연 도우미(F2 템플릿·점·단계)와 달리 순서를 기억하지 않는다: 열린 창(영상 번호)과 이 창에서 이미 보낸 글만 본다.
// 칸에 글이 있거나, 시연 모드가 꺼져 있거나, 준비한 질문이 없는 영상이면 우클릭은 평소 메뉴 그대로다.
// 질문 글은 eval/demo_script_check.py의 CASES, tools/demo_record.py와 같다 (답은 거기서 확인한다). 바꾸면 셋을 같이 바꾼다.
window.SnowmateDemoFill = (() => {
  const L1 = "6af3309a33897";                          // 재무회계 11주차(1)
  const TEXTS = {                                      // 자리(ask: 질문창, search: 검색창) → 영상 번호 → 차례대로 채울 글
    ask: {
      "course-88240": ["기말고사 언제고 범위가 어디까지예요?"],
      [L1]: ["여기 이해가 안 돼요", "세일 앤 리스백 거래는 어떻게 회계처리하나요?"],
    },
    search: { [L1]: ["고정 리스료"] },
  };
  let on = false;                                      // 서버에 못 닿거나 개발용 단독 화면(chrome.runtime 없음)이면 꺼진 채로 둔다
  function refresh() {
    try {
      chrome.runtime.sendMessage({ type: "api", path: "/demo", method: "GET" }, (res) => {
        const ok = !chrome.runtime.lastError && !!res && !!res.ok && !!res.data;
        on = ok && res.data.on !== false;
        if (ok && on !== seen) { seen = on; try { chrome.storage.local.set({ snowmateDemoSeen: on }); } catch (e) { /* 저장하지 못해도 이번 화면은 그대로 */ } }
      });
    } catch (e) { on = false; }
  }
  // 서버의 답은 페이지가 뜬 뒤 1~2초 늦게 올 때가 있다(확장이 막 깨어날 때): 그사이의 우클릭에 브라우저 메뉴가 떴다.
  // 지난번에 서버가 답한 값을 저장소에서 먼저 읽어 쓰고(몇 ms), 서버의 답이 오면 그것으로 바꾼다.
  let seen = null;
  try { chrome.storage.local.get("snowmateDemoSeen", (v) => { if (!chrome.runtime.lastError && v && seen === null && typeof v.snowmateDemoSeen === "boolean") { seen = v.snowmateDemoSeen; on = on || seen; } }); } catch (e) { /* 개발용 단독 화면 */ }
  refresh();
  try { chrome.storage.onChanged.addListener((ch) => { if (ch.snowmateDemo) refresh(); }); } catch (e) { /* 개발용 단독 화면 */ }
  // 페이지를 열 때 서버에 닿지 못했으면(서버를 늦게 켰거나 확장이 막 깨어나는 중) 꺼진 채로 남아 우클릭에 브라우저 메뉴가 떴다:
  // 켜질 때까지 몇 번 더 묻고, 창으로 돌아올 때와 우클릭이 그냥 지나갔을 때도 다시 묻는다.
  let tries = 0;
  const again = setInterval(() => { if (on || ++tries > 20) clearInterval(again); else refresh(); }, 3000);
  window.addEventListener("focus", refresh);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });

  const sent = new Set();                              // 이 창에서 이미 보낸 글 (같은 질문을 두 번 채우지 않는다)
  // 다음에 채울 글: 아직 보내지 않은 첫 글. 다 보냈으면 처음 것부터 다시.
  function next(kind, videoId) {
    const list = (TEXTS[kind] || {})[String(videoId)] || [];
    return list.find((t) => !sent.has(t)) || list[0] || "";
  }
  // input: 입력 칸, kind: "ask" | "search", videoId: 지금 영상 번호를 돌려주는 함수
  function attach(input, kind, videoId) {
    input.addEventListener("contextmenu", (e) => {
      if (!on) refresh();
      if (!on || input.value.trim()) return;
      const text = next(kind, videoId());
      if (!text) return;
      e.preventDefault();
      input.focus();
      input.value = text;
      input.dispatchEvent(new Event("input", { bubbles: true }));          // 칸 높이 맞추기, 검색은 이 신호로 바로 찾는다
    });
  }
  // texts: 화면 E2E가 시험용 글로 바꿔 끼운다 (tools/ext_e2e.py의 fill_check)
  return { attach, sent: (q) => { if (q) sent.add(String(q)); }, refresh, texts: (t) => { Object.assign(TEXTS, t); } };
})();
