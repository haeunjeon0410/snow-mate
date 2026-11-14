// 학생/교수자 화면 구분 (공유 모듈). 학생 화면은 영상 질문창만, 교수자 화면은 「학생 이해 피드백」만 보인다.
// 기본은 학생이다. 실제 도입에서는 SNOWBOARD 계정의 역할로 정하고, 지금은 시연을 위해 툴바 팝업이나 F9로 바꾼다
// (교수자 계정이 없어 역할 표시를 확인하지 못했다, F27).
window.SnowmateRole = (() => {
  // 확장을 다시 불러오면 이미 열려 있던 페이지의 옛 스크립트는 chrome API를 쓸 수 없다("Extension context invalidated"). 그때는 조용히 멈춘다 (페이지를 새로고침하면 새 스크립트가 붙는다).
  const alive = () => { try { return !!chrome.runtime.id; } catch (e) { return false; } };
  const get = () => (alive() ? chrome.storage.local.get(["snowmateRole"]).then((v) => ({ role: v.snowmateRole === "instructor" ? "instructor" : "student" })).catch(() => ({ role: "student" })) : Promise.resolve({ role: "student" }));
  const onChange = (fn) => { if (alive()) chrome.storage.onChanged.addListener((c, area) => { if (alive() && area === "local" && c.snowmateRole) get().then(fn); }); };

  // 시연용 전환 연출: 맥 스타일 유리 카드 한 장 안에 마스코트와 이름표 알약(학생 파랑, 교수자 인디고).
  // 카드가 한 번만 통 하고 튀어 오르고(과하게 흔들지 않는다), 마스코트가 한 번 까딱한 뒤 가만히 머물다 사라진다.
  function stage(role) {
    if (!alive()) return;
    const old = document.getElementById("snowmate-stage"); if (old) old.remove();
    const teacher = role === "instructor";
    const tint = teacher ? "94,92,230" : "10,132,255";
    const root = document.createElement("div");
    root.id = "snowmate-stage";
    root.style.cssText = "position:fixed;inset:0;z-index:2147483647;display:flex;align-items:center;justify-content:center;pointer-events:none";
    const card = document.createElement("div");
    card.style.cssText = "display:flex;flex-direction:column;align-items:center;gap:12px;padding:26px 40px 24px;border-radius:34px;background:rgba(255,255,255,.72);-webkit-backdrop-filter:blur(26px) saturate(1.8);backdrop-filter:blur(26px) saturate(1.8);border:1px solid rgba(255,255,255,.75);box-shadow:0 22px 60px rgba(10,20,40,.3), inset 0 1px 0 rgba(255,255,255,.9)";
    const img = document.createElement("img");
    img.src = chrome.runtime.getURL(teacher ? "img/mascot-look.png" : "img/mascot.png");
    img.style.cssText = "display:block;width:min(210px,32vmin);height:auto;filter:drop-shadow(0 8px 14px rgba(10,20,40,.22))";
    const pill = document.createElement("div");
    pill.textContent = teacher ? "교수자" : "학생";
    pill.style.cssText = `padding:6px 20px 7px;border-radius:999px;background:rgba(${tint},.9);color:#fff;font:600 15px/1.2 Pretendard,-apple-system,'Malgun Gothic',sans-serif;letter-spacing:-.01em;box-shadow:0 4px 12px rgba(${tint},.35), inset 0 1px 0 rgba(255,255,255,.35)`;
    card.append(img, pill);
    root.appendChild(card);
    (document.body || document.documentElement).appendChild(root);
    card.animate([{ opacity: 0, transform: "translateY(24px) scale(.82)" }, { opacity: 1, transform: "translateY(-4px) scale(1.035)", offset: .6 }, { opacity: 1, transform: "translateY(0) scale(1)" }], { duration: 440, easing: "cubic-bezier(.25,.9,.3,1)", fill: "forwards" });
    img.animate([{ transform: "translateY(0)" }, { transform: "translateY(-7px) rotate(-2deg)", offset: .5 }, { transform: "translateY(0)" }], { duration: 520, delay: 360, easing: "ease-in-out" });
    setTimeout(() => {
      const out = root.animate([{ opacity: 1, transform: "scale(1)" }, { opacity: 0, transform: "scale(.96)" }], { duration: 280, easing: "ease-in", fill: "forwards" });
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
