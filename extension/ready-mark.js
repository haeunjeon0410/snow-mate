// 강좌 페이지(course/view.php)의 영상 목록: 교수님 설명이 반영된 영상 이름 옆에 작은 체크 아이콘만 붙인다 (학생 화면). 영상에 들어가기 전에 알 수 있게 한다.
// 교수자가 그 강의에 보충 자료를 올렸으면 작은 교수 마스코트와 「보충」을 알약 하나로 붙인다(11/26, 보충 자료는 만든 강의에 속한다). 아직 안 연 학생에게는 노란 점, 누르면 영상으로 가지 않고 이 자리에서 크게 보기.
// 영상 번호는 videoid.js가 한 번 읽어 이 브라우저에 기억하고(교수자 화면과 같은 기억을 쓴다), 준비 여부는 서버에 묻는다(5분 동안 기억).
(() => {
  if (window !== window.top) return;
  const alive = () => { try { return !!chrome.runtime.id; } catch (e) { return false; } };
  const READY_KEY = "snowmate-ready";
  const readJson = (store, key) => { try { return JSON.parse(store.getItem(key) || "{}"); } catch (e) { return {}; } };
  const writeJson = (store, key, v) => { try { store.setItem(key, JSON.stringify(v)); } catch (e) { /* 저장 못 해도 된다 */ } };

  const ensureStyle = () => {
    if (document.getElementById("snowmate-ready-style")) return;
    const st = document.createElement("style");
    st.id = "snowmate-ready-style";
    st.textContent = ".snowmate-ready{display:inline-flex;align-items:center;justify-content:center;width:18px;height:18px;margin-left:6px;border-radius:50%;background:rgba(11,99,217,.12);color:#0b63d9;vertical-align:-3px;flex:none}"
      + ".snowmate-sup{display:inline-flex;align-items:center;gap:3px;margin-left:8px;padding:2px 8px 2px 4px;border-radius:999px;background:#eef4fe;color:#0a4fb0;font-size:11.5px;font-weight:600;line-height:16px;vertical-align:-3px;cursor:pointer;white-space:nowrap;flex:none}"
      + ".snowmate-sup:hover{background:#e1ecfd}.snowmate-sup:focus-visible{outline:2px solid #0b63d9;outline-offset:2px}"
      + ".snowmate-sup .sm-face{position:relative;display:inline-block;width:16px;height:15px}.snowmate-sup img{display:block;width:16px;height:15px}"
      + ".snowmate-sup .sm-dot{position:absolute;top:-2px;right:-3px;width:6px;height:6px;border-radius:50%;background:#f5b301;box-shadow:0 0 0 1.5px #fff}";          // 안 연 보충 자료: 노란 점 (파란 알약 위에서 더 눈에 띈다, 피드백 4차)
    document.head.appendChild(st);
  };

  const modules = () => [...document.querySelectorAll("li[id^=module-].modtype_xncommons")].filter((x) => !x.dataset.smNew).map((li) => {
    const a = li.querySelector("a.aalink");
    const cmid = a && new URL(a.getAttribute("href"), location.href).searchParams.get("id");
    return { li, cmid: /^\d+$/.test(cmid || "") ? cmid : null, name: li.querySelector(".instancename") };
  }).filter((m) => m.cmid && m.name);

  const ask = (id) => new Promise((resolve) => {
    try {
      chrome.runtime.sendMessage({ type: "api", path: `/lecture/${encodeURIComponent(id)}/status`, method: "GET" }, (res) => resolve(!chrome.runtime.lastError && res && res.ok && res.data && res.data.state === "ready" && !res.data.simulated));
    } catch (e) { resolve(false); }
  });

  // 이 강좌에 올린 보충 자료 {영상 id: {id, title}} (페이지를 열 때 한 번). 연 것은 background가 기억한다(snowmateSupSeen)
  let sups = null, seen = new Set();
  const loadSups = () => (sups ? Promise.resolve(sups) : new Promise((resolve) => {
    const c = new URLSearchParams(location.search).get("id");
    sups = {};
    if (!/^\d+$/.test(c || "")) { resolve(sups); return; }
    try {
      chrome.runtime.sendMessage({ type: "api", path: `/supplements/course?course=${c}`, method: "GET" }, (res) => {
        if (!chrome.runtime.lastError && res && res.ok && res.data) (res.data.items || []).forEach((x) => { if (Number.isInteger(x.id) && x.video_id) sups[x.video_id] = x; });
        resolve(sups);
      });
    } catch (e) { resolve(sups); }
  }));
  const supMark = (vid, x) => {
    const b = document.createElement("span");
    b.className = "snowmate-sup"; b.dataset.sid = String(x.id); b.tabIndex = 0; b.setAttribute("role", "button");
    b.title = `${x.title} 보충 자료`; b.setAttribute("aria-label", `${x.title} 보충 자료 크게 보기`);
    const face = document.createElement("span"), img = document.createElement("img");
    face.className = "sm-face"; img.src = chrome.runtime.getURL("img/mascot-prof.png"); img.alt = "";
    face.appendChild(img);
    if (!seen.has(x.id)) { const dot = document.createElement("i"); dot.className = "sm-dot"; face.appendChild(dot); }
    b.append(face, "보충");                                                        // 알약 하나로 묶어 일반 글자와 구분한다 (피드백 3차: 마스코트 + 「보충」만)
    const open = (e) => {                                                          // 영상 이름 링크 안에 있다: 영상으로 가지 않고 이 자리에서 연다
      e.preventDefault(); e.stopPropagation();
      if (window.SnowmateSlideViewer) window.SnowmateSlideViewer.open(`sup-${vid}-${x.id}`, 1);
    };
    b.addEventListener("click", open);
    b.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") open(e); });
    return b;
  };
  chrome.storage.onChanged.addListener((ch) => {                                   // 어디서든 열면 점을 끈다
    if (!ch.snowmateSupSeen) return;
    seen = new Set(ch.snowmateSupSeen.newValue || []);
    document.querySelectorAll(".snowmate-sup").forEach((b) => { if (seen.has(Number(b.dataset.sid))) b.querySelectorAll(".sm-dot").forEach((d) => d.remove()); });
  });

  let student = false;
  async function mark() {
    if (!alive()) return;
    ensureStyle();
    try { seen = new Set((await chrome.storage.local.get("snowmateSupSeen")).snowmateSupSeen || []); } catch (e) { /* 기억이 없으면 모두 새것 */ }
    await loadSups();
    const ready = readJson(sessionStorage, READY_KEY);
    const list = modules();
    let next = 0;
    const worker = async () => {
      while (next < list.length) {
        if (!student) return;                                               // 기다리는 동안 교수자로 바꿨다: 지운 표시를 다시 붙이지 않는다
        const m = list[next++];
        if (m.li.querySelector(".snowmate-ready") && m.li.querySelector(".snowmate-sup")) continue;
        const id = await window.SnowmateVideoId.resolve(m.cmid);
        if (!id) continue;
        if (!student) return;
        if (sups[id] && !m.li.querySelector(".snowmate-sup")) (m.li.querySelector(".snowmate-ready") || m.name).insertAdjacentElement("afterend", supMark(id, sups[id]));
        if (m.li.querySelector(".snowmate-ready")) continue;
        const hit = ready[id];
        const fresh = hit && Date.now() - hit[0] < 300000;
        const ok = fresh ? hit[1] : await ask(id);
        if (!fresh) { ready[id] = [Date.now(), ok]; writeJson(sessionStorage, READY_KEY, ready); }          // 기억한 값을 쓸 때는 시각을 바꾸지 않는다 (5분이 지나면 다시 묻는다)
        if (ok && student && !m.li.querySelector(".snowmate-ready")) {
          const icon = document.createElement("span");
          icon.className = "snowmate-ready"; icon.title = "교수님 설명이 반영된 영상"; icon.setAttribute("role", "img"); icon.setAttribute("aria-label", "교수님 설명이 반영된 영상");
          icon.appendChild(SMI("check", 12));
          m.name.insertAdjacentElement("afterend", icon);                                // 보충 자료 표시보다 앞에 (체크 → 마스코트)
        }
      }
    };
    await Promise.all([worker(), worker(), worker()]);                  // 동시에 3개씩만
  }

  const apply = ({ role }) => {
    student = role === "student";
    if (student) { sups = null; mark(); }                                 // 교수자 화면에서 방금 올린 보충 자료가 새로 고치지 않아도 보이게 다시 묻는다 (12/28)
    else document.querySelectorAll(".snowmate-ready, .snowmate-sup").forEach((e) => e.remove());
  };
  if (window.SnowmateRole) { window.SnowmateRole.get().then(apply); window.SnowmateRole.onChange(apply); }
})();
