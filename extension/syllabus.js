// 강의계획서 뷰어(oz.sookmyung.ac.kr의 보고서 화면) 안에서: 쪽 그림을 찍어 서버로 보낸다 (spec 14, ADR-0046).
// 강의계획서는 SNOWBOARD가 아닌 학교의 보고서 서버가 캔버스에 그림으로 그려서 글자를 읽을 수 없다. 그래서 쪽마다 캔버스를 PNG로 찍고 서버의 이미지 모델이 읽는다.
// 강좌 홈의 coursedocs.js가 만든 보이지 않는 프레임(이름이 snowmate-syl-<강좌 번호>) 안에서만 동작한다: 학생이 직접 연 강의계획서 창에서는 아무것도 하지 않는다.
// 뷰어는 읽기만 한다: 확대 비율과 「다음 쪽」 단추만 누르고, 저장·인쇄·데이터 기능은 건드리지 않는다.
(() => {
  const m = /^snowmate-syl-(\d{1,12})$/.exec(window.name || "");
  if (!m || window === window.top || (location.ancestorOrigins || [])[0] !== "https://snowboard.sookmyung.ac.kr") return;          // SNOWBOARD 강좌 화면이 만든 프레임에서만 (다른 사이트가 같은 이름의 프레임을 만들어도 찍지 않는다)
  const course = m[1], PARENT = "https://snowboard.sookmyung.ac.kr", MAX_PAGES = 8;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const byTitle = (tag, title) => [...document.querySelectorAll(tag)].find((e) => e.title === title);
  const page = () => [...document.querySelectorAll("canvas")].filter((c) => c.width > 300 && c.height > 300).sort((a, b) => b.width * b.height - a.width * a.height)[0];
  const shot = () => { const c = page(); try { return c ? c.toDataURL("image/png") : null; } catch (e) { return null; } };
  // 그림이 다 그려질 때까지: 두 번 이어서 같은 그림이 나오면(그리고 before와 다르면) 그것이 이 쪽이다. 끝내 안 바뀌면 null.
  async function settled(before, limit) {
    let last = null;
    for (const t0 = Date.now(); Date.now() - t0 < limit;) {
      await sleep(350);
      const cur = shot();
      if (cur && cur.length > 4000 && cur === last && cur !== before) return cur;
      last = cur;
    }
    return null;
  }
  const done = (ok, status) => { try { window.parent.postMessage({ sm: 1, type: "syllabus-done", ok, status: status || 0 }, PARENT); } catch (e) { /* 무시 */ } };

  async function run() {
    let first = await settled(null, 40000);                             // 뷰어가 보고서를 받아 첫 쪽을 그릴 때까지
    if (!first) return done(false);
    const zoom = byTitle("select", "확대/축소 비율");                    // 150%로 키워 찍는다: 100%(793x1123)는 표의 작은 글자가 흐리다
    if (zoom && [...zoom.options].some((o) => o.value === "150%")) {
      zoom.value = "150%";
      zoom.dispatchEvent(new Event("change", { bubbles: true }));
      first = (await settled(first, 8000)) || shot();
    }
    const pages = [first];
    while (pages.length < MAX_PAGES) {
      const next = byTitle("input", "한 페이지 다음으로 이동");
      if (!next || next.disabled) break;
      next.click();
      const img = await settled(pages[pages.length - 1], 6000);          // 마지막 쪽에서는 그림이 바뀌지 않는다
      if (!img || pages.includes(img)) break;
      pages.push(img);
    }
    chrome.runtime.sendMessage({ type: "course-syllabus", course, pages: pages.map((u) => u.split(",")[1]) }, (res) => done(!chrome.runtime.lastError && !!res && res.ok, res && res.status));
  }
  run().catch(() => done(false));
})();
