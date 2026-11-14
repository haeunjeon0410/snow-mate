// 학생/교수자 화면 구분 (공유 모듈). 학생 화면은 영상 질문창만, 교수자 화면은 「학생 이해 피드백」만 보인다.
// 기본은 학생이다. 실제 도입에서는 SNOWBOARD 계정의 역할로 정하고, 지금은 시연을 위해 툴바 팝업이나 F9로 바꾼다
// (교수자 계정이 없어 역할 표시를 확인하지 못했다, F27).
window.SnowmateRole = (() => {
  const get = () => chrome.storage.local.get(["snowmateRole"]).then((v) => ({ role: v.snowmateRole === "instructor" ? "instructor" : "student" }));
  const onChange = (fn) => chrome.storage.onChanged.addListener((c, area) => { if (area === "local" && c.snowmateRole) get().then(fn); });

  // 시연용 전환 연출: 화면 가운데에 마스코트가 튀어나와 "학생 화면/교수자 화면"을 알려 주고 다시 들어간다.
  function stage(role) {
    const old = document.getElementById("snowmate-stage"); if (old) old.remove();
    const root = document.createElement("div");
    root.id = "snowmate-stage";
    root.style.cssText = "position:fixed;inset:0;z-index:2147483647;display:flex;align-items:center;justify-content:center;pointer-events:none;background:rgba(14,18,28,.28)";
    const card = document.createElement("div");
    card.style.cssText = "display:flex;flex-direction:column;align-items:center;gap:12px;padding:26px 36px 22px;border-radius:26px;background:rgba(255,255,255,.96);box-shadow:0 18px 50px rgba(10,20,40,.35);font:700 20px Pretendard,-apple-system,'Malgun Gothic',sans-serif;letter-spacing:-.02em;color:#1c2230";
    const img = document.createElement("img");
    img.src = chrome.runtime.getURL(role === "instructor" ? "img/mascot-look.png" : "img/mascot.png");
    img.width = 120; img.height = 106; img.style.cssText = "display:block";
    const label = document.createElement("div");
    label.textContent = role === "instructor" ? "교수자 화면" : "학생 화면";
    const sub = document.createElement("div");
    sub.textContent = role === "instructor" ? "학생 이해 피드백" : "영상 속 질문";
    sub.style.cssText = "margin-top:-8px;font:500 14px Pretendard,-apple-system,'Malgun Gothic',sans-serif;color:#697284";
    card.append(img, label, sub);
    root.appendChild(card);
    (document.body || document.documentElement).appendChild(root);
    const calm = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
    const enter = calm ? [{ opacity: 0 }, { opacity: 1 }] : [{ opacity: 0, transform: "translateY(40px) scale(.7)" }, { opacity: 1, transform: "translateY(-6px) scale(1.04)", offset: .65 }, { opacity: 1, transform: "translateY(0) scale(1)" }];
    const leave = calm ? [{ opacity: 1 }, { opacity: 0 }] : [{ opacity: 1, transform: "translateY(0) scale(1)" }, { opacity: 0, transform: "translateY(40px) scale(.7)" }];
    card.animate(enter, { duration: 420, easing: "cubic-bezier(.2,.9,.3,1.2)", fill: "forwards" });
    root.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 260, fill: "forwards" });
    setTimeout(() => {
      card.animate(leave, { duration: 300, easing: "ease-in", fill: "forwards" });
      root.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 300, fill: "forwards" }).onfinish = () => root.remove();
    }, 1300);
  }

  // 역할이 바뀌면(단축키든 팝업이든) 맨 위 문서에서만 연출을 보여 준다. 처음 불러올 때는 보이지 않는다.
  if (window === window.top) {
    chrome.storage.onChanged.addListener((c, area) => {
      if (area !== "local" || !c.snowmateRole || document.visibilityState !== "visible") return;
      const role = c.snowmateRole.newValue === "instructor" ? "instructor" : "student";
      if (role !== (c.snowmateRole.oldValue === "instructor" ? "instructor" : "student")) stage(role);
    });
  }

  // 전환 단축키: F9 (Alt+Shift는 윈도우 입력기 전환과 겹쳐서 쓰지 않는다). 영상 플레이어도 F9는 쓰지 않는다.
  window.addEventListener("keydown", (e) => {
    if (e.key !== "F9" || e.ctrlKey || e.altKey || e.shiftKey || e.metaKey) return;
    e.preventDefault();
    get().then(({ role }) => {
      const next = role === "student" ? "instructor" : "student";
      chrome.storage.local.set({ snowmateRole: next });
    });
  }, true);

  return { get, onChange };
})();
