// 서버 호출은 여기서 한다. 콘텐츠 스크립트가 직접 부르면 페이지(https)의 제약을 받는다.
const SERVER = "http://localhost:8790";

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type !== "ask") return false;
  fetch(`${SERVER}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(msg.payload),
  })
    .then(async (r) => {
      const body = await r.json().catch(() => ({}));
      sendResponse(r.ok ? { ok: true, data: body } : { ok: false, status: r.status, error: body.detail || "" });
    })
    .catch(() => sendResponse({ ok: false, status: 0, error: "server_down" }));
  return true; // 비동기 응답
});
