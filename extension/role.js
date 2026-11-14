// 학생/교수자 화면 구분 (공유 모듈). 학생 화면은 영상 질문창만, 교수자 화면은 「학생 이해 피드백」만 보인다.
// 기본은 학생이다. 실제 도입에서는 SNOWBOARD 계정의 역할로 정하고, 지금은 시연을 위해 설정(옵션)의 "시연 모드"를 켰을 때만
// Alt+Shift+M으로 두 화면을 바꿀 수 있다 (교수자 계정이 없어 역할 표시를 확인하지 못했다, F27).
window.SnowmateRole = (() => {
  const get = () => chrome.storage.local.get(["snowmateRole", "snowmateDemo"]).then((v) => ({ role: v.snowmateRole === "instructor" ? "instructor" : "student", demo: !!v.snowmateDemo }));
  const onChange = (fn) => chrome.storage.onChanged.addListener((c, area) => { if (area === "local" && (c.snowmateRole || c.snowmateDemo)) get().then(fn); });

  function toast(text) {
    let t = document.getElementById("snowmate-toast");
    if (!t) {
      t = document.createElement("div");
      t.id = "snowmate-toast";
      t.style.cssText = "position:fixed;left:50%;top:18px;transform:translateX(-50%);z-index:2147483647;padding:9px 16px;border-radius:999px;background:rgba(28,34,48,.92);color:#fff;font:600 13px Pretendard,-apple-system,'Malgun Gothic',sans-serif;box-shadow:0 4px 14px rgba(0,0,0,.25);pointer-events:none;transition:opacity .25s";
      (document.body || document.documentElement).appendChild(t);
    }
    t.textContent = text; t.style.opacity = "1";
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => { t.style.opacity = "0"; }, 1600);
  }

  window.addEventListener("keydown", (e) => {
    if (!(e.altKey && e.shiftKey && e.code === "KeyM")) return;
    get().then(({ role, demo }) => {
      if (!demo) return;                                                // 시연 모드가 꺼져 있으면 아무 일도 없다
      const next = role === "student" ? "instructor" : "student";
      chrome.storage.local.set({ snowmateRole: next });
      toast(next === "instructor" ? "교수자 화면 (시연)" : "학생 화면 (시연)");
    });
  }, true);

  return { get, onChange };
})();
