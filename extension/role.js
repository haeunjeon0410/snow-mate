// 학생/교수자 화면 구분 (공유 모듈). 학생 화면은 영상 질문창만, 교수자 화면은 「학생 이해 피드백」만 보인다.
// 기본은 학생이다. 실제 도입에서는 SNOWBOARD 계정의 역할로 정하고, 지금은 시연을 위해 툴바 팝업이나 F9로 바꾼다
// (교수자 계정이 없어 역할 표시를 확인하지 못했다, F27).
window.SnowmateRole = (() => {
  const get = () => chrome.storage.local.get(["snowmateRole"]).then((v) => ({ role: v.snowmateRole === "instructor" ? "instructor" : "student" }));
  const onChange = (fn) => chrome.storage.onChanged.addListener((c, area) => { if (area === "local" && c.snowmateRole) get().then(fn); });

  // 시연용 전환 연출: 화면 가운데에 마스코트와 알약 모양 이름표("학생" 파랑, "교수자" 주황)만 튀어나왔다가 들어간다.
  function stage(role) {
    const old = document.getElementById("snowmate-stage"); if (old) old.remove();
    const teacher = role === "instructor";
    const root = document.createElement("div");
    root.id = "snowmate-stage";
    root.style.cssText = "position:fixed;inset:0;z-index:2147483647;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;pointer-events:none";
    const img = document.createElement("img");
    img.src = chrome.runtime.getURL(teacher ? "img/mascot-look.png" : "img/mascot.png");
    img.width = 132; img.height = 117;
    img.style.cssText = "display:block;filter:drop-shadow(0 8px 18px rgba(10,20,40,.35))";
    const pill = document.createElement("div");
    pill.textContent = teacher ? "교수자" : "학생";
    pill.style.cssText = `padding:7px 22px 8px;border-radius:999px;background:${teacher ? "#f28a1e" : "#0b63d9"};color:#fff;font:700 20px Pretendard,-apple-system,'Malgun Gothic',sans-serif;letter-spacing:-.01em;box-shadow:0 6px 16px rgba(10,20,40,.3), inset 0 1px 0 rgba(255,255,255,.28)`;
    root.append(img, pill);
    (document.body || document.documentElement).appendChild(root);
    const calm = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (calm) {
      root.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200, fill: "forwards" });
    } else {
      img.animate([{ opacity: 0, transform: "translateY(60px) scale(.6)" }, { opacity: 1, transform: "translateY(-12px) scale(1.06) rotate(-4deg)", offset: .55 }, { transform: "translateY(0) scale(1) rotate(3deg)", offset: .8 }, { opacity: 1, transform: "translateY(0) scale(1) rotate(0)" }], { duration: 560, easing: "ease-out", fill: "forwards" });
      pill.animate([{ opacity: 0, transform: "scale(.4)" }, { opacity: 0, transform: "scale(.4)", offset: .25 }, { opacity: 1, transform: "scale(1.12)", offset: .7 }, { opacity: 1, transform: "scale(1)" }], { duration: 560, easing: "ease-out", fill: "forwards" });
    }
    setTimeout(() => {
      const out = root.animate(calm ? [{ opacity: 1 }, { opacity: 0 }] : [{ opacity: 1, transform: "translateY(0) scale(1)" }, { opacity: 0, transform: "translateY(36px) scale(.7)" }], { duration: 300, easing: "ease-in", fill: "forwards" });
      out.onfinish = () => root.remove();
    }, 1200);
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
