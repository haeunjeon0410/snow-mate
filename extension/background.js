// 서버 호출은 여기서 한다. 콘텐츠 스크립트가 직접 부르면 페이지(https)의 제약을 받는다.
const SERVER = "http://localhost:8790";

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type === "ask") {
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
  }

  // 개발 모드: 서버가 SNOWMATE_DEV=1일 때만 {dev: true, v}를 준다. 확장 파일이 바뀌면 v가 달라진다.
  if (msg.type === "dev-version") {
    fetch(`${SERVER}/dev/extension-version`)
      .then((r) => r.json())
      .then(sendResponse)
      .catch(() => sendResponse({ dev: false }));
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
});
