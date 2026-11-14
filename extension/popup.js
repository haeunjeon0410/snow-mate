// 툴바 팝업: 학생/교수자 화면 전환(시연용)과 교수자 접근 코드. 모두 이 브라우저(chrome.storage.local)에만 저장한다.
const $ = (id) => document.getElementById(id), msg = $("msg");
const say = (t, ok) => { msg.textContent = t; msg.style.color = ok ? "var(--ok)" : "var(--bad)"; };
const tabs = [...document.querySelectorAll(".seg button")];

function show(role, hasKey) {
  tabs.forEach((b) => b.setAttribute("aria-selected", String(b.dataset.role === role)));
  $("codeForm").hidden = role !== "instructor";
  if (role === "instructor" && hasKey) say("연결됨", true);
}
const load = () => chrome.storage.local.get(["snowmateRole", "snowmateKey"]).then((v) => show(v.snowmateRole === "instructor" ? "instructor" : "student", !!v.snowmateKey));
load();
chrome.storage.onChanged.addListener(load);                       // 단축키로 바뀐 것도 반영한다
tabs.forEach((b) => b.addEventListener("click", () => chrome.storage.local.set({ snowmateRole: b.dataset.role })));

$("codeForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const key = $("key").value.trim();
  if (!key) return say("코드를 입력해 주세요.");
  await chrome.storage.local.set({ snowmateKey: key });
  chrome.runtime.sendMessage({ type: "api", path: "/videos", method: "GET" }, (res) => {
    if (chrome.runtime.lastError || !res) return say("서버에 연결하지 못했습니다.");
    if (res.ok) { $("key").value = ""; return say("연결됨", true); }
    chrome.storage.local.remove("snowmateKey");
    say(res.status === 401 ? "코드가 맞지 않습니다." : "확인하지 못했습니다.");
  });
});
