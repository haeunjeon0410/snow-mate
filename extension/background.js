// 서버 호출은 여기서 한다. 콘텐츠 스크립트가 직접 부르면 페이지(https)의 제약을 받는다.
const DEFAULT_SERVER = "http://127.0.0.1:8790";   // localhost는 Windows에서 연결마다 약 2초가 더 걸린다(IPv6를 먼저 시도). F35
// 서버 주소는 팝업에서 바꿀 수 있다(다른 PC의 서버를 터널로 쓸 때). 서비스 워커가 다시 시작되면 저장된 값을 읽을 때까지 요청을 기다린다.
let SERVER = DEFAULT_SERVER;
// 설치용 ZIP에 든 preset.json(교수자 접근 코드)을 처음 한 번 저장한다: 받는 사람이 코드를 직접 넣지 않게. 저장소의 extension/에는 이 파일이 없어서 이 PC에서는 아무 일도 없다.
const presetReady = fetch(chrome.runtime.getURL("preset.json")).then((r) => (r.ok ? r.json() : null)).then(async (p) => {
  if (!p) return;
  if (p.key) {
    const v = await chrome.storage.local.get("snowmateKey");
    if (!v.snowmateKey) await chrome.storage.local.set({ snowmateKey: String(p.key) });
  }
  if (p.gh && p.gh.repo && p.gh.token) await chrome.storage.local.set({ snowmateTunnelSrc: { repo: String(p.gh.repo), token: String(p.gh.token) } });          // 팀원 묶음: 터널 주소를 읽을 곳
}).catch(() => {});

// 팀원 PC: 하은 님이 start-demo.bat을 켤 때마다 터널 주소가 바뀌므로, 런처가 저장소의 tunnel 브랜치에 올린 server.json을 읽어 서버 주소를 스스로 맞춘다(tools/demo_launcher.py).
// 묶음의 preset.json에 저장소와 읽기 전용 키가 있을 때만 한다(이 PC처럼 저장소에서 바로 불러오면 하지 않는다). 1분에 한 번까지.
let tunnelCheckedAt = 0;
async function followTunnel(force = false) {
  if (!force && Date.now() - tunnelCheckedAt < 60000) return;
  tunnelCheckedAt = Date.now();
  try {
    await presetReady;
    const { snowmateTunnelSrc: src } = await chrome.storage.local.get("snowmateTunnelSrc");
    if (!src) return;
    try {                                                                          // 팀원이 자기 PC에서 서버를 켰으면(「서버켜기.bat」) 터널보다 그쪽을 쓴다: 하은 님 PC가 꺼져 있어도 된다
      const own = await fetch(`${DEFAULT_SERVER}/health`, { cache: "no-store", signal: AbortSignal.timeout(1500) });
      if (own.ok) { if (SERVER !== DEFAULT_SERVER) await chrome.storage.local.set({ snowmateServer: DEFAULT_SERVER }); return; }
    } catch (e) { /* 이 PC에 서버가 없다: 터널 주소로 */ }
    const r = await fetch(`https://api.github.com/repos/${src.repo}/contents/server.json?ref=tunnel`, { headers: { Authorization: `Bearer ${src.token}`, Accept: "application/vnd.github.raw+json" }, cache: "no-store" });
    if (!r.ok) return;
    const url = String((await r.json()).url || "");
    if (/^https:\/\/[a-z0-9-]+\.trycloudflare\.com$/.test(url) && url !== SERVER) await chrome.storage.local.set({ snowmateServer: url });
  } catch (e) { /* 인터넷이 없거나 아직 올리지 않았다: 다음에 */ }
}
// 팀원 PC: 「업데이트.bat」이 GitHub에서 받은 새 파일로 이 폴더를 덮어쓰고 manifest.json의 version_name에 받은 커밋을 적는다(tools/teammate/update.ps1).
// 확장은 자기 파일을 바꿀 수 없지만, 압축해제된 확장이 자기 파일을 읽으면 디스크의 지금 내용이 보이고 getManifest()는 불러올 때의 값이라 둘이 다르면 스스로 다시 불러온다.
// 저장소에서 바로 불러온 개발 PC에는 version_name이 없어서 확인하지 않는다.
const loadedBuild = chrome.runtime.getManifest().version_name || "";
async function checkUpdated() {
  try {
    const m = await (await fetch(chrome.runtime.getURL("manifest.json"), { cache: "no-store" })).json();
    if ((m.version_name || "") !== loadedBuild) chrome.runtime.reload();
  } catch (e) { /* 덮어쓰는 중이면 다음 확인 때 */ }
}
if (loadedBuild) {
  chrome.alarms.create("snowmate-update", { periodInMinutes: 0.5 });
  chrome.alarms.onAlarm.addListener((a) => { if (a.name === "snowmate-update") { checkUpdated(); followTunnel(); } });
  checkUpdated();
  followTunnel(true);
}
let serverLoaded = false;
// 보충 자료를 연 학생 수: 학생 역할일 때만, 이 확장 설치의 무작위 값(사람을 가리키지 않는다)과 함께 보낸다. 서버는 해시만 저장하고 같은 설치는 한 번만 센다.
async function countSupplement(id, what, extra) {
  try {
    const { snowmateRole: role, snowmateInstall } = await chrome.storage.local.get(["snowmateRole", "snowmateInstall"]);
    if (role === "instructor") return;
    let install = snowmateInstall;
    if (!install) { install = crypto.randomUUID().replace(/-/g, ""); await chrome.storage.local.set({ snowmateInstall: install }); }
    await serverReady;
    await fetch(`${SERVER}/supplement/${id}/${what}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ install, ...extra }) });
  } catch (e) { /* 세지 못해도 학생 화면에는 영향이 없다 */ }
}
const countSupplementView = (id) => countSupplement(id, "view", {});
// 보충 자료 북마크 (ADR-0047): 이 브라우저에 번호 목록(snowmateSupMarks)으로 두고(「내 학습 기록」이 보인다), 북마크한 학생 수는 서버가 본 학생 수와 같은 방식으로 센다
async function markSupplement(id, on) {
  const cur = ((await chrome.storage.local.get("snowmateSupMarks")).snowmateSupMarks || []).filter((x) => Number.isInteger(x) && x !== id);
  await chrome.storage.local.set({ snowmateSupMarks: on ? [id, ...cur].slice(0, 200) : cur });
  countSupplement(id, "save", { on });
}
const serverReady = chrome.storage.local.get("snowmateServer").then((v) => { if (v.snowmateServer) SERVER = v.snowmateServer; serverLoaded = true; });
chrome.storage.onChanged.addListener((ch) => { if (ch.snowmateServer) SERVER = ch.snowmateServer.newValue || DEFAULT_SERVER; });

// 질문은 포트로 받는다: 서버가 답을 조각으로 보내 주는 동안 질문창에 바로 전달한다 (SSE: event/data 블록이 빈 줄로 구분된다).
chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== "ask-stream") return;
  const abort = new AbortController();
  port.onDisconnect.addListener(() => abort.abort());          // 질문창이 닫히면 서버 호출도 끊는다
  port.onMessage.addListener(async (payload) => {
    await serverReady;
    const send = (event, data) => { try { port.postMessage({ event, data }); } catch (e) { /* 이미 닫힘 */ } };
    try {
      const r = await fetch(`${SERVER}/ask/stream`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload), signal: abort.signal });
      if (!r.ok) {
        const body = await r.json().catch(() => ({}));
        return send("error", { status: r.status, error: body.detail || "" });
      }
      const reader = r.body.getReader(), dec = new TextDecoder();
      let buf = "", ended = false;
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const block = buf.slice(0, i);
          buf = buf.slice(i + 2);
          const ev = (block.match(/^event: (.+)$/m) || [])[1], data = (block.match(/^data: (.+)$/m) || [])[1];
          if (ev && data) { send(ev, JSON.parse(data)); if (ev === "done" || ev === "error") ended = true; }
        }
      }
      if (!ended) send("error", { status: 0, error: "server_down" });          // 끝 표시 없이 닫혔다: 바로 실패로 알린다
    } catch (e) {
      if (!abort.signal.aborted) send("error", { status: 0, error: "server_down" });
    }
  });
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  followTunnel();                                                                  // 쓰는 동안 터널 주소를 따라간다 (1분에 한 번까지, 팀원 묶음에서만)
  if (serverLoaded) return handleMessage(msg, sender, sendResponse);
  serverReady.then(() => handleMessage(msg, sender, sendResponse));                // 서비스 워커가 막 시작됐으면 저장된 주소를 읽은 뒤 처리한다
  return true;
});
// PDF는 서버가 내어 줄 수 있을 때만 새 탭으로 연다 (실패하면 날것의 오류 글이나 연결 오류 화면이 열리던 것). 실패는 부른 곳이 그 자리에서 알린다
function openChecked(url, sendResponse) {
  fetch(url).then((r) => {
    if (!r.ok) return sendResponse({ ok: false, status: r.status });
    return chrome.tabs.create({ url }).then(() => sendResponse({ ok: true }), () => sendResponse({ ok: false, status: 0 }));          // 두 번째 요청은 서버가 기억해 둔 PDF를 그대로 준다
  }).catch(() => sendResponse({ ok: false, status: 0 }));
}
const courseStatus = new Map();                       // 강좌 번호 → {at, p}: 같은 페이지의 두 스크립트가 같은 것을 묻는다
// Q&A 글 틀 요청: 같은 질문은 한 번만 보내고 결과를 잠깐 둔다. 글쓰기 화면이 뜨기 전에 미리 요청해 두면 화면이 열렸을 때 바로 채울 수 있다.
const draftJobs = new Map();
function getDraft(d) {
  const body = { video_id: String(d.videoId || ""), t: Number(d.t) || 0, question: String(d.question || "").slice(0, 500) };
  const key = JSON.stringify(body);
  if (!draftJobs.has(key)) {
    draftJobs.set(key, fetch(`${SERVER}/qna/draft`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then((r) => r.json().then((data) => ({ ok: r.ok, data }))).catch(() => ({ ok: false }))
      .then((out) => { if (!out.ok) draftJobs.delete(key); return out; }));          // 실패는 기억하지 않는다: 곧바로 다시 누르면 서버의 글 틀을 다시 받아 본다
    setTimeout(() => draftJobs.delete(key), 120000);
  }
  return draftJobs.get(key);
}
function handleMessage(msg, _sender, sendResponse) {
  // 개발 모드: 서버가 SNOWMATE_DEV=1일 때만 {dev: true, v}를 준다. 확장 파일이 바뀌면 v가 달라진다.
  if (msg.type === "api") {                           // 대시보드가 쓰는 주소. 정해진 읽기(GET)와 글 만들기(POST)만 받는다
    const path = String(msg.path), post = msg.method === "POST";
    const allowed = post ? /^\/(report|demo|demo\/reset|reviews\/\d+|supplement|supplement\/draft|supplement\/preview|supplement\/\d+\/delete|lecture\/[A-Za-z0-9_-]{1,64}\/(prepare|reset)(\?course=[A-Za-z0-9_-]{1,32}(&week=\d{1,2})?)?)$/.test(path) : /^\/(health$|videos(\?course=[A-Za-z0-9_-]{1,32})?$|insights\?video_id=[A-Za-z0-9_-]{1,64}(&light=true)?$|forwards\?video_id=[A-Za-z0-9_-]{1,64}$|reviews\?video_id=[A-Za-z0-9_-]{1,64}$|suggestions\?video_id=[A-Za-z0-9_-]{1,64}$|supplements\?video_id=[A-Za-z0-9_-]{1,64}$|supplements\/result\?video_id=[A-Za-z0-9_-]{1,64}$|supplement\/evidence\?video_id=[A-Za-z0-9_-]{1,64}&src=[^&#]{1,60}$|supplements\/course\?course=[A-Za-z0-9_-]{1,32}$|watchmap\?video_id=[A-Za-z0-9_-]{1,64}$|semester\?course=[A-Za-z0-9_-]{1,32}$|demo$|lecture\/[A-Za-z0-9_-]{1,64}\/(status|files|chapters|summary|recap)$|lecture\/[A-Za-z0-9_-]{1,64}\/(chapters|summary)\?cached=1$|lecture\/[A-Za-z0-9_-]{1,64}\/search\?q=[^&#]{1,900}$)/.test(path);
    if (!allowed) { sendResponse({ ok: false }); return false; }
    chrome.storage.local.get("snowmateKey").then(({ snowmateKey }) => {        // 교수자 접근 코드 (옵션 화면에서 넣는다). 서버가 맞는지 확인한다
      const headers = { "X-Snowmate-Key": snowmateKey || "" };
      if (post) headers["Content-Type"] = "application/json";
      return fetch(`${SERVER}${path}`, post ? { method: "POST", headers, body: JSON.stringify(msg.body) } : { headers })
        .then((r) => r.json().then((data) => sendResponse({ ok: r.ok, status: r.status, data })));
    }).catch(() => sendResponse({ ok: false }));
    return true;
  }
  if (msg.type === "supplement-view") {               // 학생이 보충 자료를 열었다 (크게 보기)
    const id = Number(msg.id);
    if (Number.isInteger(id) && id >= 1) {
      countSupplementView(id);
      chrome.storage.local.get("snowmateSupSeen").then((v) => {                    // 이 브라우저에서 연 보충 자료: 강좌 홈 목록의 「새」 점을 끈다 (어디서 열든 같은 기억)
        const seen = (v.snowmateSupSeen || []).filter((x) => x !== id).concat(id).slice(-300);
        return chrome.storage.local.set({ snowmateSupSeen: seen });
      }).catch(() => {});
    }
    sendResponse({ ok: true });
    return false;
  }
  if (msg.type === "supplement-mark") {               // 학생이 보충 자료를 북마크했다(또는 뺐다)
    const id = Number(msg.id);
    if (!Number.isInteger(id) || id < 1) { sendResponse({ ok: false }); return false; }
    markSupplement(id, !!msg.on).then(() => sendResponse({ ok: true }), () => sendResponse({ ok: false }));
    return true;
  }
  if (msg.type === "open-summary-pdf") {              // 단원 정리 PDF (피드백 7차): 서버가 저장해 둔 요약을 A4로 그려 내려받기로 준다
    const vid = String(msg.videoId || "");
    if (!/^[A-Za-z0-9_-]{1,64}$/.test(vid)) { sendResponse({ ok: false }); return false; }
    openChecked(`${SERVER}/lecture/${vid}/summary.pdf`, sendResponse);
    return true;
  }
  if (msg.type === "open-pdf") {                      // 올린 보충 자료 PDF를 받는다 (서버가 내려받기로 준다: 교수자는 SNOWBOARD에 올리고, 학생은 내 학습 기록·시트에서 받는다)
    const id = Number(msg.id);
    if (!Number.isInteger(id) || id < 1) { sendResponse({ ok: false }); return false; }
    countSupplementView(id);                          // 학생이 PDF를 받았으면 본 것으로 센다 (교수자 역할은 세지 않는다)
    openChecked(`${SERVER}/supplement/${id}.pdf`, sendResponse);
    return true;
  }
  if (msg.type === "lecture-chunk") {                 // 교수자가 고른 영상 파일의 조각을 서버로 보낸다 (base64로 받아 원래 바이트로 되돌림, spec 4)
    const offset = Number(msg.offset);
    if (!/^[A-Za-z0-9_-]{1,64}$/.test(String(msg.videoId)) || !Number.isInteger(offset) || offset < 0) { sendResponse({ ok: false }); return false; }
    chrome.storage.local.get("snowmateKey").then(({ snowmateKey }) => {
      const bin = atob(String(msg.base64 || ""));
      const bytes = Uint8Array.from(bin, (c) => c.charCodeAt(0));
      return fetch(`${SERVER}/lecture/${msg.videoId}/upload?offset=${offset}`, { method: "PUT", headers: { "X-Snowmate-Key": snowmateKey || "", "Content-Type": "application/octet-stream" }, body: bytes })
        .then((r) => sendResponse({ ok: r.ok, status: r.status }));
    }).catch(() => sendResponse({ ok: false }));
    return true;
  }
  if (msg.type === "material-status") {               // 이 영상의 강의 내용이 이미 준비됐는지 (준비됐으면 PDF를 다시 받지 않는다)
    fetch(`${SERVER}/materials/status?video_id=${encodeURIComponent(msg.videoId)}`)
      .then((r) => r.json().then((data) => sendResponse({ ok: r.ok, data }))).catch(() => sendResponse({ ok: false }));
    return true;
  }
  if (msg.type === "material-meta") {                // 이 영상이 어느 강좌의 몇 주차인지 서버에 알린다 (이미 적혀 있으면 서버가 무시한다)
    const c = msg.course || {};
    fetch(`${SERVER}/materials/meta`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ video_id: msg.videoId, course: String(c.id), course_title: String(c.title || "").slice(0, 80), week: Number.isInteger(c.week) ? c.week : null, title: String(msg.title || "").slice(0, 120) }) })
      .then((r) => sendResponse({ ok: r.ok })).catch(() => sendResponse({ ok: false }));
    return true;
  }
  if (msg.type === "ingest-pdf") {                    // 학생의 SNOWBOARD 로그인으로 받은 강의자료 PDF를 서버로 보낸다 (base64로 받아 원래 바이트로 되돌림)
    const bin = atob(String(msg.base64 || ""));
    const bytes = Uint8Array.from(bin, (c) => c.charCodeAt(0));
    const course = msg.course && /^[A-Za-z0-9_-]{1,32}$/.test(String(msg.course.id)) ? `&course=${msg.course.id}&course_title=${encodeURIComponent(String(msg.course.title || "").slice(0, 80))}${Number.isInteger(msg.course.week) ? `&week=${msg.course.week}` : ""}` : "";
    fetch(`${SERVER}/ingest/pdf?video_id=${encodeURIComponent(msg.videoId)}&title=${encodeURIComponent(msg.title || "")}${course}`, { method: "POST", headers: { "Content-Type": "application/pdf" }, body: bytes })
      .then((r) => r.json().catch(() => ({})).then((data) => sendResponse({ ok: r.ok, status: r.status, data }))).catch(() => sendResponse({ ok: false, status: 0 }));
    return true;
  }
  if (msg.type === "course-status") {                 // 강좌 홈: 서버가 이 강좌를 아는지, 공지사항·강의계획서를 이미 갖고 있는지 (spec 14)
    if (!/^[A-Za-z0-9_-]{1,32}$/.test(String(msg.course))) { sendResponse({ ok: false }); return false; }
    const key = String(msg.course), hit = courseStatus.get(key);
    if (!hit || Date.now() - hit.at > 30000) {                                     // 강좌 홈 마스코트와 공지 수집이 같은 페이지에서 따로 물었다: 30초 안에는 한 번만 묻는다
      const p = fetch(`${SERVER}/course/status?course=${encodeURIComponent(key)}`).then((r) => r.json().then((data) => ({ ok: r.ok, data }))).catch(() => ({ ok: false }));
      courseStatus.set(key, { at: Date.now(), p });
      p.then((res) => { if (!res.ok) courseStatus.delete(key); });               // 실패는 기억하지 않는다
    }
    courseStatus.get(key).p.then(sendResponse);
    return true;
  }
  if (msg.type === "course-notices" || msg.type === "course-syllabus") {      // 강좌 홈에서 읽은 공지 글, 강의계획서의 쪽 그림을 서버에 알린다. 접근 코드가 있으면 붙인다(터널로 쓸 때 서버가 바로 믿는 기준)
    const p = msg.type === "course-notices" ? msg.payload || {} : { course: msg.course, pages: msg.pages };
    const bad = !/^[A-Za-z0-9_-]{1,32}$/.test(String(p.course)) || (msg.type === "course-notices" ? !Array.isArray(p.items) : !Array.isArray(p.pages) || !p.pages.length || p.pages.length > 8);
    if (bad) { sendResponse({ ok: false }); return false; }
    const body = msg.type === "course-notices"
      ? { course: p.course, reporter: String(p.reporter || ""), items: p.items.slice(0, 20), present: Array.isArray(p.present) ? p.present.slice(0, 200) : null }
      : { course: p.course, pages: p.pages.map(String) };
    chrome.storage.local.get("snowmateKey").then(({ snowmateKey }) =>
      fetch(`${SERVER}/course/${msg.type === "course-notices" ? "notices" : "syllabus"}`, { method: "POST", headers: { "Content-Type": "application/json", "X-Snowmate-Key": snowmateKey || "" }, body: JSON.stringify(body) })
        .then((r) => {
          if (r.ok) courseStatus.delete(String(p.course));                       // 받아 두었으니 이 강좌의 상태(아는 강좌인가)가 바뀌었을 수 있다: 마스코트가 다시 물을 때 새로 묻는다
          return r.json().catch(() => ({})).then((data) => sendResponse({ ok: r.ok, status: r.status, data }));
        })).catch(() => sendResponse({ ok: false, status: 0 }));
    return true;
  }
  if (msg.type === "qna") {                           // Q&A 글쓰기 화면을 열고, 채울 질문을 맡겨 둔다 (등록은 학생이 직접 누른다)
    const d = msg.draft || {};
    chrome.storage.local.get(["snowmateQnaUrl", "snowmateQnaUrls", "snowmateVideoCourse"]).then((st) => {
      // 이 영상이 속한 강좌의 Q&A 게시판으로 (여러 과목을 듣는 학생이 다른 과목 게시판에 쓰지 않게). 강좌를 모르면 가장 최근에 알게 된 주소. 강좌 홈에서 온 질문은 강좌 번호를 직접 준다.
      const course = /^\d{1,12}$/.test(String(d.course || "")) ? String(d.course) : (st.snowmateVideoCourse || {})[String(d.videoId || "")];
      const snowmateQnaUrl = course ? (st.snowmateQnaUrls || {})[course] : st.snowmateQnaUrl;          // 강좌를 아는데 그 강좌의 주소를 모르면 다른 과목 게시판을 열지 않는다 (질문창이 질문을 복사해 둔다)
      if (!/^https:\/\/snowboard\.sookmyung\.ac\.kr\/mod\/ubboard\/write\.php\?id=\d+$/.test(String(snowmateQnaUrl))) return sendResponse({ ok: false });
      const pending = { videoId: String(d.videoId || ""), t: Number(d.t) || 0, question: String(d.question || "").slice(0, 500), at: Date.now() };
      getDraft(pending);                                                                  // 글쓰기 화면이 뜨는 동안 서버가 틀을 만들어 두게 먼저 요청한다
      return chrome.storage.local.set({ snowmatePendingQna: pending }).then(() => chrome.tabs.create({ url: snowmateQnaUrl })).then(() => sendResponse({ ok: true }));
    }).catch(() => sendResponse({ ok: false }));
    return true;
  }
  if (msg.type === "slide") {                         // 질문창이 "8쪽"을 눌렀을 때: 서버가 저장해 둔 쪽 화면을 data 주소로 돌려준다
    const page = Number(msg.page);
    if (!/^[A-Za-z0-9_-]{1,64}$/.test(String(msg.videoId)) || !Number.isInteger(page) || page < 1) { sendResponse({ ok: false }); return false; }
    fetch(`${SERVER}/slides/${msg.videoId}/${page}`)
      .then(async (r) => {
        if (!r.ok) return sendResponse({ ok: false });
        const bytes = new Uint8Array(await r.arrayBuffer());
        let bin = ""; for (let i = 0; i < bytes.length; i += 8192) bin += String.fromCharCode(...bytes.subarray(i, i + 8192));
        sendResponse({ ok: true, url: `data:image/jpeg;base64,${btoa(bin)}` });
      }).catch(() => sendResponse({ ok: false }));
    return true;
  }
  if (msg.type === "slide-count") {                   // 강의자료의 전체 쪽수 (확대 보기가 이전·다음 쪽 단추를 정할 때 쓴다)
    if (!/^[A-Za-z0-9_-]{1,64}$/.test(String(msg.videoId))) { sendResponse({ ok: false }); return false; }
    fetch(`${SERVER}/slides/${msg.videoId}`).then((r) => r.json().then((data) => sendResponse({ ok: r.ok, pages: Number(data.pages) || 0, title: typeof data.title === "string" ? data.title.slice(0, 80) : null }))).catch(() => sendResponse({ ok: false }));          // title: 그 강의 이름 (크게 보기 제목)
    return true;
  }
  if (msg.type === "ask-warm") {                      // 입력을 멈춘 질문의 임베딩을 서버가 미리 만들어 둔다 (답을 기다리지 않는다, 실패해도 무시)
    fetch(`${SERVER}/ask/warm`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ video_id: String(msg.videoId || ""), question: String(msg.question || "").slice(0, 500) }) }).catch(() => {});
    return false;
  }
  if (msg.type === "qa-ingest") {                    // Q&A 게시판에서 읽은 교수님 답을 서버에 알린다 (서버가 개인정보를 가리고 두 설치 이상이 확인해야 켠다, R19)
    const p = msg.payload || {};
    if (!/^[A-Za-z0-9_-]{1,64}$/.test(String(p.video_id)) || !/^[A-Za-z0-9_-]{1,32}$/.test(String(p.course)) || !Array.isArray(p.items)) { sendResponse({ ok: false }); return false; }
    fetch(`${SERVER}/qa/ingest`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ video_id: p.video_id, course: p.course, reporter: String(p.reporter || ""), items: p.items.slice(0, 10) }) })
      .then((r) => r.json().catch(() => ({})).then((data) => sendResponse({ ok: r.ok, data }))).catch(() => sendResponse({ ok: false }));
    return true;
  }
  if (msg.type === "watch") {                         // 되감기·일시정지 횟수를 익명으로 서버에 모은다 (영상 id와 30초 구간별 횟수뿐, R17)
    const p = msg.payload || {};
    if (/^[A-Za-z0-9_-]{1,64}$/.test(String(p.video_id)) && Array.isArray(p.items)) {
      fetch(`${SERVER}/watch`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ video_id: p.video_id, items: p.items.slice(0, 40) }) }).catch(() => {});
    }
    return false;
  }
  if (msg.type === "qna-draft") {                     // Q&A 글에 채울 제목과 본문 (서버가 틀에 맞춰 만든다). 글쓰기 화면을 열 때 이미 요청해 둔 것이 있으면 그것을 받는다
    getDraft(msg).then(sendResponse);
    return true;
  }
  if (msg.type === "forward") {                       // 학생이 Q&A에 등록한 질문을 서버가 집계하도록 알린다 (익명, 서버가 개인정보를 가려서 저장)
    fetch(`${SERVER}/forward`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(msg.payload) })
      .then(async (r) => {
        const body = await r.json().catch(() => ({}));
        sendResponse(r.ok ? { ok: true } : { ok: false, status: r.status, error: body.detail || "" });
      })
      .catch(() => sendResponse({ ok: false, status: 0, error: "server_down" }));
    return true;
  }
  if (msg.type === "dev-version") {
    fetch(`${SERVER}/dev/extension-version`)
      .then((r) => r.json())
      .then(sendResponse)
      .catch(() => sendResponse(null));                  // 서버에 닿지 않으면 "모른다"로 답한다 (개발 모드가 아니라는 뜻이 아니다)
    return true;
  }
  if (msg.type === "dev-log") {                       // 서버가 개발 모드일 때만 로그로 남는다
    fetch(`${SERVER}/dev/log`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ src: msg.src, msg: msg.msg }) }).catch(() => {});
    return false;
  }
  if (msg.type === "dev-reload") {
    chrome.runtime.reload();
    return false;
  }
  return false;
}
