// 영상 위에 얹는 요소(손잡이, 질문창, 인사 칩)의 위치와 크기를 화면 크기에서 계산한다. 어떤 화면에서도 아래 재생 막대를 가리지 않고 화면 밖으로 나가지 않게 하는 규칙을 한곳에 모은다.
// 화면에 닿지 않는 순수한 계산이라 node로 여러 화면 크기를 시험할 수 있다 (tests/layout_check.js).
// 단위는 모두 CSS 픽셀이다 (브라우저 확대·축소와 화면 배율은 이미 반영되어 있다). vp = {w, h}는 영상 문서(iframe)의 보이는 영역이다.
(() => {
  const GAP = 13;                       // 재생 막대와 우리 요소 사이의 간격
  const BAR_MIN = 30, BAR_MAX = 120;    // 재생 막대 높이로 받아들이는 범위 (이상한 값은 걸러 낸다)
  const BAR_DEFAULT = 36;               // 막대를 못 잰 때(플레이어가 아직 안 떴을 때)의 값
  const SIZE_MIN = { w: 320, h: 380 };
  const EDGE = 12;                      // 질문창이 화면 가장자리와 두는 여유

  const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);

  // 재생 막대 높이: 플레이어의 컨트롤 영역 위쪽 가장자리에서 화면 아래까지. 못 재거나 이상하면 기본값.
  function barHeight(vp, controlsTop) {
    if (!Number.isFinite(controlsTop) || controlsTop <= vp.h * 0.5) return BAR_DEFAULT;
    return clamp(Math.round(vp.h - controlsTop), BAR_MIN, BAR_MAX);
  }

  // 질문창 아래 가장자리와 화면 아래 사이의 거리 (막대 위에 얹는다)
  const panelBottom = (bar) => bar + GAP;

  // 질문창 기본 크기: 화면이 크면 조금 더 크게, 작으면 작게. 위아래·좌우 여유를 남긴다.
  function panelDefault(vp, bar) {
    return clampPanel({ w: Math.round(vp.w * 0.24), h: Math.round((vp.h - panelBottom(bar) - 24) * 0.9) }, vp, bar, { w: 330, max: { w: 480, h: 600 } });
  }

  // 크기를 화면 안으로 맞춘다: 최소 크기와 화면 크기 사이, 막대와 위쪽 여유를 침범하지 않게. 화면이 최소 크기보다 작으면 화면에 맞추는 것이 우선이다.
  function clampPanel(size, vp, bar, opt = {}) {
    const maxW = Math.min(opt.max ? opt.max.w : 960, vp.w - 2 * EDGE);
    const maxH = Math.min(opt.max ? opt.max.h : 1400, vp.h - panelBottom(bar) - EDGE);
    const minW = Math.min(opt.w || SIZE_MIN.w, maxW), minH = Math.min(SIZE_MIN.h, maxH);
    return { w: Math.round(clamp(size.w, minW, maxW)), h: Math.round(clamp(size.h, minH, maxH)) };
  }

  // 질문창의 자리 (오른쪽 아래, 막대 위)
  function panelRect(size, vp, bar) {
    const bottom = vp.h - panelBottom(bar);
    return { left: vp.w - size.w, top: bottom - size.h, right: vp.w, bottom };
  }

  // 손잡이의 아래쪽 거리. 교수님 영상(오른쪽 영상)을 가리지 않는 자리: 영상 바로 아래에 자리가 있으면 거기, 없으면 영상 위, 그것도 없으면 막대 위쪽 구석.
  function buttonBottom(vp, bar, videoRects, btnH = 96, gap = 10) {
    const right = (videoRects || []).filter((r) => r.width > 40 && r.height > 40 && r.left > vp.w * 0.45);
    let bottom = bar + 34;
    if (right.length) {
      const r = right.reduce((a, c) => (c.bottom > a.bottom ? c : a));
      const roomBelow = vp.h - (bar + GAP) - (r.bottom + gap);
      if (roomBelow >= btnH) bottom = vp.h - (r.bottom + gap + btnH);
      else if (r.top - gap - btnH >= 40) bottom = vp.h - (r.top - gap);
    }
    return Math.max(bar + GAP, Math.round(bottom));
  }

  // 컨트롤 줄의 챕터 이름이 쓸 수 있는 폭: 시작점(left)부터 그 오른쪽에 있는 첫 플레이어 단추(배속·전체 화면 등) 앞까지.
  // 오른쪽 단추 자리를 고정값으로 빼면 단추가 더 있거나 넓은 플레이어에서 이름이 배속 단추 밑으로 들어간다. ctrls는 같은 줄의 단추들 [{left}] (컨트롤 줄 기준 좌표)
  function chapterRoom(barW, left, ctrls, gap = 12) {
    let limit = barW;
    for (const c of ctrls || []) if (Number.isFinite(c.left) && c.left > left + 4 && c.left < limit) limit = c.left;
    return Math.max(0, Math.floor(limit - left - gap));
  }

  const api = { GAP, SIZE_MIN, barHeight, panelBottom, panelDefault, clampPanel, panelRect, buttonBottom, chapterRoom };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else window.SnowmateLayout = api;
})();
