// 학생/교수자 화면 구분 (공유 모듈). 학생 화면은 영상 질문창만, 교수자 화면은 「학생 이해 피드백」만 보인다.
// 기본은 학생이다. 실제 도입에서는 SNOWBOARD 계정의 역할로 정하고, 지금은 시연을 위해 툴바 팝업이나 F9로 바꾼다
// (교수자 계정이 없어 역할 표시를 확인하지 못했다, F27).
window.SnowmateRole = (() => {
  // 확장을 다시 불러오면 이미 열려 있던 페이지의 옛 스크립트는 chrome API를 쓸 수 없다("Extension context invalidated"). 그때는 조용히 멈춘다 (페이지를 새로고침하면 새 스크립트가 붙는다).
  const alive = () => { try { return !!chrome.runtime.id; } catch (e) { return false; } };
  const get = () => (alive() ? chrome.storage.local.get(["snowmateRole"]).then((v) => ({ role: v.snowmateRole === "instructor" ? "instructor" : "student" })).catch(() => ({ role: "student" })) : Promise.resolve({ role: "student" }));
  const onChange = (fn) => { if (alive()) chrome.storage.onChanged.addListener((c, area) => { if (alive() && area === "local" && c.snowmateRole) get().then(fn); }); };

  // 시연용 전환 연출: 큰 마스코트가 통 하고 한 번 튀어 오르고, 그 아래에 맥 스타일 유리 알약으로 "학생"/"교수자"만 뜬다. 박스와 색 구분은 없다.
  // 이 페이지(SNOWBOARD)에는 Pretendard가 없어서 확장의 글꼴 파일을 한 번 등록한다.
  function ensureFont() {
    if (document.getElementById("snowmate-role-font")) return;
    const st = document.createElement("style");
    st.id = "snowmate-role-font";
    st.textContent = `@font-face{font-family:"Pretendard";font-weight:600;font-display:swap;src:url("${chrome.runtime.getURL("fonts/Pretendard-SemiBold.woff2")}") format("woff2")}`;
    (document.head || document.documentElement).appendChild(st);
  }

  function stage(role) {
    if (!alive()) return;
    const old = document.getElementById("snowmate-stage"); if (old) old.remove();
    ensureFont();
    const teacher = role === "instructor";
    const root = document.createElement("div");
    root.id = "snowmate-stage";
    root.style.cssText = "position:fixed;inset:0;z-index:2147483647;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;pointer-events:none";
    const img = document.createElement("img");
    img.src = chrome.runtime.getURL(teacher ? "img/mascot-prof.png" : "img/mascot.png");
    img.style.cssText = "display:block;width:min(260px,40vmin);height:auto;filter:drop-shadow(0 14px 26px rgba(10,20,40,.36))";
    const pill = document.createElement("div");
    pill.textContent = teacher ? "교수자" : "학생";
    pill.style.cssText = "padding:6px 20px 7px;border-radius:999px;background:rgba(255,255,255,.8);-webkit-backdrop-filter:blur(20px) saturate(1.8);backdrop-filter:blur(20px) saturate(1.8);border:1px solid rgba(255,255,255,.7);color:#1c2230;font:600 15px/1.2 Pretendard,-apple-system,BlinkMacSystemFont,'Malgun Gothic',sans-serif;letter-spacing:-.01em;box-shadow:0 4px 14px rgba(10,20,40,.22), inset 0 1px 0 rgba(255,255,255,.85)";
    root.append(img, pill);
    (document.body || document.documentElement).appendChild(root);
    img.animate([{ opacity: 0, transform: "translateY(44px) scale(.78)" }, { opacity: 1, transform: "translateY(-6px) scale(1.04)", offset: .6 }, { opacity: 1, transform: "translateY(0) scale(1)" }], { duration: 460, easing: "cubic-bezier(.25,.9,.3,1)", fill: "forwards" });
    pill.animate([{ opacity: 0, transform: "translateY(-6px)" }, { opacity: 0, transform: "translateY(-6px)", offset: .4 }, { opacity: 1, transform: "translateY(0)" }], { duration: 460, easing: "ease-out", fill: "forwards" });
    setTimeout(() => {
      const out = root.animate([{ opacity: 1, transform: "scale(1)" }, { opacity: 0, transform: "scale(.95)" }], { duration: 280, easing: "ease-in", fill: "forwards" });
      out.onfinish = () => root.remove();
    }, 1400);
  }

  // 역할이 바뀌면(단축키든 팝업이든) 맨 위 문서에서만 연출을 보여 준다. 처음 불러올 때는 보이지 않는다.
  if (window === window.top) {
    if (alive()) chrome.storage.onChanged.addListener((c, area) => {
      if (!alive() || area !== "local" || !c.snowmateRole || document.visibilityState !== "visible") return;
      const role = c.snowmateRole.newValue === "instructor" ? "instructor" : "student";
      if (role !== (c.snowmateRole.oldValue === "instructor" ? "instructor" : "student")) stage(role);
    });
  }

  // 전환 단축키: F9 (Alt+Shift는 윈도우 입력기 전환과 겹쳐서 쓰지 않는다). 영상 플레이어도 F9는 쓰지 않는다.
  window.addEventListener("keydown", (e) => {
    if (e.key !== "F9" || e.ctrlKey || e.altKey || e.shiftKey || e.metaKey) return;
    if (!alive()) return;
    e.preventDefault();
    get().then(({ role }) => {
      const next = role === "student" ? "instructor" : "student";
      if (alive()) chrome.storage.local.set({ snowmateRole: next });
    });
  }, true);

  return { get, onChange };
})();
