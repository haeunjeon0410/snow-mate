// 시연 모드에서만: 강좌 화면의 빈 곳이나 홈 마스코트를 우클릭하면 시연할 강의가 있는 주차로 내려간다 (plan.md 12/25).
// 현장 시연(4분)에서 11주차까지 여섯 화면을 스크롤하는 시간을 줄이려는 것이다. 화면은 평소처럼 스크롤되어 내려가고, 다른 것은 바꾸지 않는다.
// 링크·단추·입력 칸·그림 위, 글자를 고른 상태, 시연 모드가 꺼진 화면에서는 우클릭이 평소대로다(브라우저 메뉴).
(() => {
  const TARGET = { "88240": "11주차(1)" };            // 강좌 번호 → 그 주차에 있는 강의 이름의 앞부분 (재무회계 11주차)
  const course = new URLSearchParams(location.search).get("id") || "";
  let on = false;
  function refresh() {
    try {
      chrome.runtime.sendMessage({ type: "api", path: "/demo", method: "GET" }, (res) => {
        on = !chrome.runtime.lastError && !!res && !!res.ok && !!res.data && res.data.on !== false;
      });
    } catch (e) { on = false; }
  }
  refresh();
  try { chrome.storage.onChanged.addListener((ch) => { if (ch.snowmateDemo) refresh(); }); } catch (e) { /* 확장이 새로 고쳐진 뒤의 옛 페이지 */ }
  // 페이지를 열 때 서버에 닿지 못했으면(서버를 늦게 켰거나 확장이 막 깨어나는 중) 꺼진 채로 남아 우클릭에 브라우저 메뉴가 떴다:
  // 켜질 때까지 몇 번 더 묻고, 창으로 돌아올 때와 우클릭이 그냥 지나갔을 때도 다시 묻는다.
  let tries = 0;
  const again = setInterval(() => { if (on || ++tries > 20) clearInterval(again); else refresh(); }, 3000);
  window.addEventListener("focus", refresh);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  document.addEventListener("contextmenu", (e) => {
    const label = document.documentElement.dataset.snowmateJump || TARGET[course];          // dataset: 화면 E2E가 시험용 강의 이름을 넣는다
    const t = e.target;
    if (!on) refresh();
    if (!on || !label || !(t instanceof Element) || String(getSelection()).trim()) return;
    if (!t.closest("#snowmate-home-btn") && t.closest("a, button, input, textarea, select, img, video, iframe, [contenteditable], [id^='snowmate-']")) return;
    const link = [...document.querySelectorAll("li.section a")].find((a) => a.textContent.includes(label));
    const sec = link && link.closest("li.section");
    if (!sec) return;
    e.preventDefault();
    window.scrollTo({ top: Math.max(0, sec.getBoundingClientRect().top + window.scrollY - 70), behavior: "smooth" });
  });
})();
