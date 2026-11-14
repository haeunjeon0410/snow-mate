// 시연 설정: 시연 모드, 현재 화면(학생/교수자), 교수자 접근 코드. 모두 이 브라우저(chrome.storage.local)에만 저장한다.
const $ = (id) => document.getElementById(id), msg = $("msg");
const say = (t, ok) => { msg.textContent = t; msg.style.color = ok ? "#1a7f4b" : "#c0392b"; };
const radios = () => [...document.querySelectorAll("input[name=role]")];
const load = () => chrome.storage.local.get(["snowmateRole", "snowmateDemo", "snowmateKey"]).then((v) => {
  $("demo").checked = !!v.snowmateDemo;
  radios().forEach((r) => { r.checked = r.value === (v.snowmateRole === "instructor" ? "instructor" : "student"); });
  if (v.snowmateKey) say("접근 코드가 저장돼 있어요.", true);
});
load();
chrome.storage.onChanged.addListener(load);          // 단축키로 바뀐 화면도 여기에 반영한다
$("demo").addEventListener("change", () => chrome.storage.local.set({ snowmateDemo: $("demo").checked }));
radios().forEach((r) => r.addEventListener("change", () => { if (r.checked) chrome.storage.local.set({ snowmateRole: r.value }); }));
$("save").addEventListener("click", async () => {
  const key = $("key").value.trim();
  if (!key) return say("코드를 입력해 주세요.");
  await chrome.storage.local.set({ snowmateKey: key });
  chrome.runtime.sendMessage({ type: "api", path: "/videos", method: "GET" }, (res) => {
    if (chrome.runtime.lastError || !res) return say("서버에 연결하지 못했어요.");
    if (res.ok) { $("key").value = ""; return say("확인됐어요.", true); }
    chrome.storage.local.remove("snowmateKey");
    say(res.status === 401 ? "코드가 맞지 않아요." : "확인하지 못했어요. 잠시 뒤 다시 시도해 주세요.");
  });
});
$("clear").addEventListener("click", async () => { await chrome.storage.local.remove("snowmateKey"); $("key").value = ""; say("코드를 지웠어요.", true); });
