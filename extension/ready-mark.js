// 강좌 페이지(course/view.php)의 영상 목록: 교수님 설명이 반영된 영상 이름 옆에 작은 체크 아이콘만 붙인다 (학생 화면). 영상에 들어가기 전에 알 수 있게 한다.
// 영상 번호는 항목의 보기 페이지(viewer.php)에서 한 번 읽어 이 브라우저에 기억하고(교수자 화면과 같은 기억을 쓴다), 준비 여부는 서버에 묻는다(5분 동안 기억).
(() => {
  if (window !== window.top) return;
  const alive = () => { try { return !!chrome.runtime.id; } catch (e) { return false; } };
  const CACHE_KEY = "snowmate-cmid-video", READY_KEY = "snowmate-ready";
  const readJson = (store, key) => { try { return JSON.parse(store.getItem(key) || "{}"); } catch (e) { return {}; } };
  const writeJson = (store, key, v) => { try { store.setItem(key, JSON.stringify(v)); } catch (e) { /* 저장 못 해도 된다 */ } };

  const ensureStyle = () => {
    if (document.getElementById("snowmate-ready-style")) return;
    const st = document.createElement("style");
    st.id = "snowmate-ready-style";
    st.textContent = ".snowmate-ready{display:inline-flex;align-items:center;justify-content:center;width:18px;height:18px;margin-left:6px;border-radius:50%;background:rgba(11,99,217,.12);color:#0b63d9;vertical-align:-3px;flex:none}";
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

  async function mark() {
    if (!alive()) return;
    ensureStyle();
    const ids = readJson(localStorage, CACHE_KEY), ready = readJson(sessionStorage, READY_KEY);
    const list = modules();
    let next = 0;
    const worker = async () => {
      while (next < list.length) {
        const m = list[next++];
        if (m.li.querySelector(".snowmate-ready")) continue;
        let id = ids[m.cmid];
        if (!id) {
          try {
            const html = await (await fetch(`/mod/xncommons/viewer.php?id=${encodeURIComponent(m.cmid)}`, { credentials: "include" })).text();
            id = (html.match(/cmaker\.sookmyung\.ac\.kr\/em\/([A-Za-z0-9_-]{1,64})/) || [])[1] || null;
          } catch (e) { id = null; }
          if (id) { ids[m.cmid] = id; writeJson(localStorage, CACHE_KEY, ids); }
        }
        if (!id) continue;
        const hit = ready[id];
        const ok = hit && Date.now() - hit[0] < 300000 ? hit[1] : await ask(id);
        ready[id] = [Date.now(), ok]; writeJson(sessionStorage, READY_KEY, ready);
        if (ok && !m.li.querySelector(".snowmate-ready")) {
          const icon = document.createElement("span");
          icon.className = "snowmate-ready"; icon.title = "교수님 설명이 반영된 영상"; icon.setAttribute("role", "img"); icon.setAttribute("aria-label", "교수님 설명이 반영된 영상");
          icon.appendChild(SMI("check", 12));
          m.name.insertAdjacentElement("afterend", icon);
        }
      }
    };
    await Promise.all([worker(), worker(), worker()]);                  // 동시에 3개씩만
  }

  const apply = ({ role }) => {
    if (role === "student") mark();
    else document.querySelectorAll(".snowmate-ready").forEach((e) => e.remove());
  };
  if (window.SnowmateRole) { window.SnowmateRole.get().then(apply); window.SnowmateRole.onChange(apply); }
})();
