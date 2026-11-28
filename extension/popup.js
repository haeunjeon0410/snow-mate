// 툴바 팝업: 학생/교수자 화면 전환(시연용), 시연 모드, 교수자 접근 코드. 화면 전환과 코드는 이 브라우저(chrome.storage.local)에만, 시연 모드는 서버에 저장한다.
const $ = (id) => document.getElementById(id), msg = $("msg");
const say = (t, ok) => { msg.textContent = t; msg.style.color = ok ? "var(--ok)" : "var(--bad)"; };
const tabs = [...document.querySelectorAll(".seg button")];

function show(role) {
  tabs.forEach((b) => b.setAttribute("aria-selected", String(b.dataset.role === role)));
  $("codeForm").hidden = true;
  if (role !== "instructor") return;
  // 서버가 코드를 요구할 때만(401) 입력칸을 보인다. 내 PC 시연 서버는 코드 없이 열려 있다.
  chrome.runtime.sendMessage({ type: "api", path: "/videos", method: "GET" }, (res) => {
    if (chrome.runtime.lastError || !res) return;
    if (res.ok) { say("", true); return; }
    if (res.status === 401 || res.status === 503) $("codeForm").hidden = false;
  });
}
const load = () => chrome.storage.local.get(["snowmateRole"]).then((v) => show(v.snowmateRole === "instructor" ? "instructor" : "student"));
load();
chrome.storage.onChanged.addListener(load);                       // 단축키로 바뀐 것도 반영한다
tabs.forEach((b) => b.addEventListener("click", () => chrome.storage.local.set({ snowmateRole: b.dataset.role })));

// 시연 모드: 켜면 가상 데이터(가상 질문·열람·북마크·전달, 내 학습 기록의 예시)까지, 끄면 실제 기록만 보인다. 서버에 남아 교수자·학생 화면이 모두 따른다.
// 바꾸면 snowmateDemo를 적어 열린 화면(교수자 화면, 내 학습 기록)이 다시 그려지게 한다.
const demo = $("demo"), demoSay = (t) => { $("demoMsg").textContent = t; };
chrome.runtime.sendMessage({ type: "api", path: "/demo", method: "GET" }, (res) => {
  if (chrome.runtime.lastError || !res || !res.ok) return;
  demo.checked = !!res.data.on; demo.disabled = false;
});
demo.addEventListener("change", () => {
  const on = demo.checked;
  demo.disabled = true;
  chrome.runtime.sendMessage({ type: "api", path: "/demo", method: "POST", body: { on } }, (res) => {
    demo.disabled = false;
    if (chrome.runtime.lastError || !res || !res.ok) {
      demo.checked = !on; demoSay(res && res.status === 401 ? "교수자 접근 코드가 필요합니다." : "바꾸지 못했습니다.");
      if (res && res.status === 401) $("codeForm").hidden = false;                // 코드를 넣을 칸을 바로 보인다 (교수자 탭에만 있어 학생 탭에서는 찾을 수 없던 것)
      return;
    }
    demoSay("");
    demo.checked = !!res.data.on;
    chrome.storage.local.set({ snowmateDemo: { on: demo.checked, at: Date.now() } });
  });
});

// 시연 도우미 (guide.js): 이 브라우저에만. 켜면 멈춘 단계부터 이어 간다. 「처음 상태로」가 첫 단계로 되돌린다.
const guide = $("guide");
chrome.storage.local.get("snowmateGuide").then((v) => { guide.checked = !!(v.snowmateGuide && v.snowmateGuide.on); });
guide.addEventListener("change", async () => {
  const g = (await chrome.storage.local.get("snowmateGuide")).snowmateGuide || { step: 0, tpl: {} };
  await chrome.storage.local.set({ snowmateGuide: { ...g, on: guide.checked } });
});

$("codeForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const key = $("key").value.trim();
  if (!key) return say("코드를 입력해 주세요.");
  if (/[^ -~]/.test(key)) return say("코드가 맞지 않습니다.");                // 접근 코드는 영문·숫자라서, 한글 등은 서버에 보내지 않아도 틀린 코드다 (헤더에 넣으면 요청 자체가 실패해 다른 오류로 보인다)
  await chrome.storage.local.set({ snowmateKey: key });
  chrome.runtime.sendMessage({ type: "api", path: "/videos", method: "GET" }, (res) => {
    if (chrome.runtime.lastError || !res) return say("서버에 연결하지 못했습니다.");
    if (res.ok) { $("key").value = ""; return say("연결됨", true); }
    chrome.storage.local.remove("snowmateKey");
    say(res.status === 401 ? "코드가 맞지 않습니다." : "확인하지 못했습니다.");
  });
});

// 서버가 켜져 있는지 보여 준다: 꺼져 있으면 질문창이 오류를 내므로, 먼저 알아볼 수 있게 한다.
function checkServer() {
  const box = $("server");
  chrome.runtime.sendMessage({ type: "api", path: "/health", method: "GET" }, (res) => {
    const up = !chrome.runtime.lastError && res && res.ok;
    box.textContent = up ? "서버 연결됨" : "서버에 연결되지 않았습니다";
    box.className = up ? "up" : "down";
  });
}
checkServer();

const addrSay = (t) => { $("addrMsg").textContent = t; $("addrMsg").style.color = "var(--bad)"; };
// 서버 주소: 비워 두면 이 PC의 서버(127.0.0.1:8790). 다른 PC의 서버를 터널 주소로 쓸 때 붙여 넣는다. 처음 쓰는 주소는 크롬이 허용을 한 번 묻는다.
chrome.storage.local.get("snowmateServer").then((v) => { $("addr").value = v.snowmateServer || ""; if (v.snowmateServer) $("adv").open = true; });          // 바꿔 둔 주소가 있으면 펼쳐서 보여 준다
$("serverForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  let addr = $("addr").value.trim().replace(/\/+$/, "");
  if (addr && !/^https?:\/\//i.test(addr)) addr = "https://" + addr;
  if (addr) {
    try {
      const ok = await chrome.permissions.request({ origins: [new URL(addr).origin + "/*"] });
      if (!ok) return addrSay("주소 사용을 허용해 주세요.");
    } catch (err) { return addrSay("주소 형식이 맞지 않습니다."); }
    await chrome.storage.local.set({ snowmateServer: addr });
  } else {
    await chrome.storage.local.remove("snowmateServer");
  }
  addrSay("");
  checkServer();
});

// 처음 상태로(시연을 처음부터 다시 할 때): 내가 저장한 기록을 모두 비우고 처음 상태(가상 질문과 단원 정리 북마크)로 다시 채운다. 지워지는 것이 있어서 두 번 눌러야 실행한다.
const resetBtn = $("resetLog"), resetSay = (t, ok) => { $("resetMsg").textContent = t; $("resetMsg").style.color = ok ? "var(--ok)" : "var(--bad)"; };
let resetArmed = 0, resetAt = 0;
// 처음 상태로(11/26 넓힘): 시연·시험을 처음 쓰는 학생처럼 다시 하려면 「한 번만」 기억도 지운다 — 연 보충 자료(강좌 홈의 노란 점),
// 보충 자료 북마크(예시는 다시 채움), 강좌 홈 질문창 안내 말풍선(그 페이지의 저장소라 snowmateResetAt을 보고 coursechat.js가 지운다)
const ONCE_KEYS = ["snowmateMarks", "snowmateDemoSeeded", "snowmateDemoSeeded2", "snowmateDemoSeeded3", "snowmateDemoSeeded4", "snowmateInsSaved", "snowmateSupSeen", "snowmateReviewed", "snowmateSupMarks"];          // snowmateReviewed: 예전 판이 남긴 기억 (지금은 쓰지 않는다)
resetBtn.addEventListener("click", async () => {
  if (!resetArmed) {
    resetAt = Date.now();
    resetArmed = setTimeout(() => { resetArmed = 0; resetBtn.textContent = "처음 상태로"; resetSay(""); }, 4000);
    resetBtn.textContent = "한 번 더 누르면 초기화";
    return;
  }
  if (Date.now() - resetAt < 700) return;          // 빠르게 두 번 누른 것(더블 클릭)은 한 번으로 본다
  clearTimeout(resetArmed); resetArmed = 0; resetBtn.textContent = "처음 상태로"; resetBtn.disabled = true; resetSay("채우는 중");
  await chrome.storage.local.remove(ONCE_KEYS);
  const g = (await chrome.storage.local.get("snowmateGuide")).snowmateGuide;          // 시연 도우미도 첫 단계와 첫 템플릿으로 (켜고 끈 것은 그대로)
  if (g) await chrome.storage.local.set({ snowmateGuide: { on: !!g.on, step: 0, tpl: {} } });          // 교수자 화면에서 추가한 항목·업로드 기록도 함께 (instructor.js)
  await chrome.storage.local.set({ snowmateResetAt: Date.now() });
  await window.SnowmateDemoMarks.ensure();
  const done = (await chrome.storage.local.get("snowmateDemoSeeded4")).snowmateDemoSeeded4;
  resetBtn.disabled = false;
  done ? resetSay("처음 상태로 돌렸습니다", true) : resetSay("서버가 꺼져 있어 기록만 비웠습니다");          // 서버가 꺼져 있으면 예시는 채워지지 않는다 (다음에 학습 기록을 열 때 채운다)
});
