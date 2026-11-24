// 학습 기록의 예시: 처음 「내 학습 기록」을 열 때 한 번, 가상의 학생 질문 몇 개와 실제 강의 영상의 단원 정리·확인 문제 북마크를 기록(chrome.storage.local)에 미리 채워 둔다.
// 학생이 저장하는 기록은 그 위에 쌓인다. 예시 항목은 id가 demo-로 시작하고, 한 번 채운 뒤에는(지워도) 다시 채우지 않는다. 질문과 답은 가상의 예시다 (실제 학생 데이터가 아니다).
(() => {
  const KEY = "snowmateMarks", PREFIX = "demo-";
  const api = (path) => new Promise((resolve) => { try { chrome.runtime.sendMessage({ type: "api", path, method: "GET" }, (r) => resolve(chrome.runtime.lastError || !r || !r.ok ? null : r.data)); } catch (e) { resolve(null); } });
  const REC = "6aa8d82159f4f", DP = "6ab47b791f539", AN = "6a990245329b7";            // 알고리즘(002)의 재귀·동적 계획법(1)·알고리즘 분석(1)
  const QUESTIONS = [
    [REC, 905, "하노이 탑에서 원판이 하나 늘 때마다 이동 횟수가 왜 두 배가 되나요?", "n개를 옮기려면 먼저 n−1개를 가운데 기둥으로 옮기고, 가장 큰 원판 1개를 목적지로 옮긴 뒤, 다시 n−1개를 목적지로 옮깁니다. 그래서 T(n) = 2T(n−1) + 1이 되고, 전개하면 이동 횟수는 2의 n제곱에 가까워집니다."],
    [REC, 1740, "점화식 T(n) = 2T(n−1) + k를 어떻게 전개하나요?", "T(n−1)을 같은 식으로 바꿔 넣으면 T(n) = 4T(n−2) + (2+1)k가 되고, 계속하면 T(n) = 2의 n−1제곱 · T(1) + (2의 n−2제곱 + … + 2 + 1)k가 됩니다. 괄호 안은 등비수열의 합이라 전체는 O(2ⁿ)입니다."],
    [REC, 2850, "병합 정렬의 시간 복잡도는 왜 O(n log n)인가요?", "병합 단계가 O(n)이고, 배열을 절반씩 나누므로 단계가 log n번 반복됩니다. T(n) = 2T(n/2) + f(n)을 전개하면 n·T(1) + log n · f(n)이 되어 O(n log n)입니다."],
    [DP, 1560, "메모이제이션과 동적 계획법은 뭐가 다른가요?", "메모이제이션은 재귀로 풀면서 계산한 결과를 저장해 다시 쓰는 방식이고, 동적 계획법은 작은 부분 문제부터 순서를 정해 배열을 채워 가는 방식입니다. 같은 부분 문제를 반복해서 풀지 않는다는 점은 같습니다."],
    [DP, 2400, "동적 계획법은 배열을 채우는 알고리즘인가요?", "아니요. 교수님은 동적 계획법을 반복 없이 백트래킹을 하는 기법이라고 설명하셨습니다. 배열은 정답을 저장하는 흔한 방식일 뿐 정의는 아닙니다."],
    [AN, 1320, "빅오 표기법에서 상수는 왜 무시하나요?", "점근 표기법은 입력이 커질 때의 증가율만 보기 때문에 상수 배는 영향이 없습니다. 그래서 합·곱 규칙과 함께, 가장 빠르게 증가하는 항만 남기고 상수 계수를 뺍니다."],
  ];

  async function put(vid, items) {
    const all = (await chrome.storage.local.get(KEY))[KEY] || {};
    const rec = all[vid] || { items: [] };
    rec.items = rec.items.filter((x) => !String(x.id).startsWith(PREFIX)).concat(items);
    rec.updated = Date.now();
    all[vid] = rec;
    await chrome.storage.local.set({ [KEY]: all });
  }

  async function seed() {
    const D = window.SnowmateDetail, now = Date.now(), by = {};
    const add = (vid, it) => { (by[vid] = by[vid] || []).push({ ...it, id: `${PREFIX}${Object.values(by).flat().length}`, at: now - Object.values(by).flat().length * 3600e3 }); };
    QUESTIONS.forEach(([vid, t, text, answer]) => add(vid, { kind: "q", t, text, answer, sources: [] }));
    for (const vid of [REC, DP]) {                                                      // 단원 정리 북마크: 서버에 있는 실제 요약을 그대로 담는다
      const [s, c] = await Promise.all([api(`/lecture/${vid}/summary`), api(`/lecture/${vid}/chapters`)]);
      if (s && s.headline) add(vid, { kind: "b", src: "s", t: 0, text: String(s.headline).replace(/\*\*/g, "").slice(0, 200), answer: "", detail: D.summaryDetail(s, (c && c.chapters) || []) });
    }
    for (const [vid, picks] of [[REC, [0, 2]], [DP, [1]]]) {                              // 확인 문제 북마크
      const q = await api(`/lecture/${vid}/quiz`);
      (picks.map((i) => q && (q.items || [])[i]).filter(Boolean)).forEach((it) => add(vid, { kind: "b", src: "z", t: it.t || 0, text: String(it.q).slice(0, 200), answer: String(it.choices[it.answer] || "").slice(0, 300), detail: D.quizDetail(it) }));
    }
    for (const [vid, items] of Object.entries(by)) await put(vid, items);
    return Object.values(by).flat().length;
  }

  const DONE = "snowmateDemoSeeded";
  async function ensure() {                                                              // 처음 한 번만 채운다 (서버가 꺼져 있었으면 다음에 다시 시도)
    if ((await chrome.storage.local.get(DONE))[DONE]) return;
    if (!(await api("/health"))) return;
    await seed();
    await chrome.storage.local.set({ [DONE]: Date.now() });                             // 서버에 그 영상이 없어도 한 번으로 끝낸다: 방문마다 서버를 부르거나 지운 예시를 되살리지 않게
  }
  window.SnowmateDemoMarks = { ensure };
})();
