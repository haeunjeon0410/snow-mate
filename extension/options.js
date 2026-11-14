// 교수자 접근 코드를 이 브라우저에만 저장한다 (chrome.storage.local). 저장 전에 서버에 물어서 맞는지 확인한다.
const $ = (id) => document.getElementById(id), msg = $("msg");
const say = (t, ok) => { msg.textContent = t; msg.style.color = ok ? "#1a7f4b" : "#c0392b"; };
chrome.storage.local.get("snowmateKey").then(({ snowmateKey }) => { if (snowmateKey) say("접근 코드가 저장돼 있어요.", true); });
$("save").addEventListener("click", async () => {
  const key = $("key").value.trim();
  if (!key) return say("코드를 입력해 주세요.");
  await chrome.storage.local.set({ snowmateKey: key });
  chrome.runtime.sendMessage({ type: "api", path: "/videos", method: "GET" }, (res) => {
    if (chrome.runtime.lastError || !res) return say("서버에 연결하지 못했어요.");
    if (res.ok) return say("확인됐어요. 강의 페이지를 새로고침하면 메뉴가 나타나요.", true);
    chrome.storage.local.remove("snowmateKey");
    say(res.status === 401 ? "코드가 맞지 않아요." : "확인하지 못했어요. 잠시 뒤 다시 시도해 주세요.");
  });
});
$("clear").addEventListener("click", async () => { await chrome.storage.local.remove("snowmateKey"); $("key").value = ""; say("지웠어요.", true); });
