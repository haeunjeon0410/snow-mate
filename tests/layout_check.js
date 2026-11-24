// 여러 화면 크기에서 영상 위 요소의 자리를 시험한다 (extension/layout.js). 실행: node tests/layout_check.js
const L = require("../extension/layout.js");
let failed = 0;
const ok = (cond, msg) => { if (!cond) { failed++; console.log("FAIL", msg); } };

// 화면 크기(영상 문서의 보이는 영역). 작은 노트북부터 4K까지, 가로로 긴 것과 높이가 낮은 것을 포함한다.
const SIZES = [[800, 480], [1024, 560], [1280, 600], [1366, 620], [1440, 760], [1536, 700], [1720, 694], [1920, 900], [2560, 1260], [3440, 1300], [3840, 2000]];
// 재생 막대 높이: 작은 화면 35, 큰 화면 더 큰 경우까지
const BARS = [35, 48, 64];

for (const [w, h] of SIZES) {
  for (const bar of BARS) {
    const vp = { w, h };
    const tag = `${w}x${h} bar=${bar}`;
    const bottomOffset = L.panelBottom(bar);
    ok(bottomOffset >= bar, `${tag}: 질문창 아래 거리가 막대보다 작다`);

    // 기본 크기와 사용자가 끌어서 키운/줄인 크기 모두 화면 안, 막대 위에 있어야 한다
    for (const size of [L.panelDefault(vp, bar), L.clampPanel({ w: 9999, h: 9999 }, vp, bar), L.clampPanel({ w: 10, h: 10 }, vp, bar), L.clampPanel({ w: 440, h: 620 }, vp, bar)]) {
      const r = L.panelRect(size, vp, bar);
      ok(r.left >= 0, `${tag}: 질문창이 왼쪽 밖 (${JSON.stringify(size)})`);
      ok(r.top >= 0, `${tag}: 질문창이 위쪽 밖 (${JSON.stringify(size)})`);
      ok(r.right <= w && r.bottom <= h - bar, `${tag}: 질문창이 막대를 가린다 (bottom=${r.bottom}, 막대 위쪽=${h - bar})`);
      ok(size.w >= Math.min(L.SIZE_MIN.w, w - 24) && size.h >= Math.min(L.SIZE_MIN.h, h - bottomOffset - 12), `${tag}: 질문창이 너무 작다 (${JSON.stringify(size)})`);
    }
    const d = L.panelDefault(vp, bar);
    ok(d.w <= 560 && d.h <= 680, `${tag}: 기본 크기가 너무 크다 (${JSON.stringify(d)})`);

    // 손잡이: 막대 위, 화면 안. 교수님 영상(오른쪽)과 겹치지 않아야 한다 (영상 배치는 실제 플레이어 비율: 슬라이드 2/3, 교수님 1/3 가운데)
    const pw = Math.round(w / 3), ph = Math.round(pw * 9 / 16);
    const prof = { left: w - pw, top: Math.round((h - bar - ph) / 2), width: pw, height: ph };
    prof.right = prof.left + prof.width; prof.bottom = prof.top + prof.height;
    const bBottom = L.buttonBottom(vp, bar, [{ left: 0, top: 5, width: w - pw, height: h - bar - 11, right: w - pw, bottom: h - bar - 6 }, prof]);
    const bTop = h - bBottom - 96;
    ok(bBottom >= bar, `${tag}: 손잡이가 막대를 가린다 (bottom=${bBottom})`);
    ok(bTop >= 0, `${tag}: 손잡이가 화면 위로 나간다 (top=${bTop})`);
    const overlapsProf = !(bTop + 96 <= prof.top || bTop >= prof.bottom);
    // 작은 화면에서는 영상 위아래 어디에도 자리가 없을 수 있다. 그때는 막대 위 구석에 두므로 겹침을 허용하지만, 자리가 있으면 겹치지 않아야 한다.
    const roomBelow = h - (bar + L.GAP) - (prof.bottom + 10) >= 96, roomAbove = prof.top - 10 - 96 >= 40;
    if (roomBelow || roomAbove) ok(!overlapsProf, `${tag}: 자리가 있는데 손잡이가 교수님 영상을 가린다 (top=${bTop}, 영상 ${prof.top}-${prof.bottom})`);
  }
}

// 재생 막대 높이 읽기
ok(L.barHeight({ w: 1720, h: 694 }, 659) === 35, "막대 높이 읽기(35)");
ok(L.barHeight({ w: 1720, h: 694 }, NaN) === 36, "못 잰 막대는 기본값");
ok(L.barHeight({ w: 1720, h: 694 }, 100) === 36, "화면 위쪽의 이상한 값은 버린다");
ok(L.barHeight({ w: 1720, h: 694 }, 690) === 30, "너무 작은 값은 하한으로");
ok(L.barHeight({ w: 1720, h: 694 }, 300) === 36, "화면 절반 위쪽은 막대가 아니다");

if (failed) { console.log(`${failed}개 실패`); process.exit(1); }
console.log(`layout ok (${SIZES.length * BARS.length}개 조합)`);

// 컨트롤 줄의 챕터 이름 폭: 오른쪽 첫 플레이어 단추(배속 등) 앞에서 멈춘다. 실제 cmaker 플레이어(1376px)에서 잰 자리: 시간 표시 끝 185, 배속 1284~1346, 전체 화면 1346~1376 (11/24)
{
  const real = [{ left: 9 }, { left: 48 }, { left: 87 }, { left: 1284 }, { left: 1346 }];
  const room = L.chapterRoom(1376, 195, real);
  ok(195 + room <= 1284 - 8, `챕터 이름이 배속 단추에 닿는다 (끝 ${195 + room})`);
  const more = [...real, { left: 1150 }, { left: 1210 }];                                       // 오른쪽에 단추가 더 있는 플레이어
  ok(195 + L.chapterRoom(1376, 195, more) <= 1150 - 8, "오른쪽 단추가 늘면 그 앞에서 멈춘다");
  ok(L.chapterRoom(1376, 195, []) > 1000, "오른쪽 단추가 없으면 끝까지 쓴다");
  ok(L.chapterRoom(400, 195, [{ left: 260 }]) < 90, "좁은 화면에서는 폭이 90 아래라 숨길 수 있다");
  ok(L.chapterRoom(1376, 195, [{ left: 87 }, { left: 233 - 200 }]) > 1000, "시작점보다 왼쪽에 있는 요소는 세지 않는다");
}
if (failed) process.exit(1);
