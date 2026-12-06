// 대화형 기획 데모: 왼쪽은 안내 에이전트와의 대화, 오른쪽은 스토리 바이블을 한눈에 보는 기획 보드.
// 선택지는 기존 엔드포인트(propose / choose / edit / PATCH bible)를 그대로 부른다.
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const cut = (s, n) => { s = String(s ?? ""); return s.length > n ? s.slice(0, n) + "…" : s; };

const STAGE_NAMES = { 1: "셀링포인트", 2: "로그라인", 3: "인물", 4: "시놉시스", 5: "15단계 장", 6: "파트·에피소드", 7: "초반 6화" };
const KEYS = { 1: "selling_point", 2: "logline", 3: "cast", 4: "synopsis", 5: "structure", 6: "parts", 7: "opening" };
const ACT_COLOR = ["#257de0", "#00b894", "#f47230", "#8a63d2", "#d6456b"];

let S = { pid: null, bible: null, pending: {}, comp: null, focus: "", history: [], replay: null, busy: false };

// ---------------------------------------------------------------- 서버

// 공개 데모(허깅페이스 Space)에서 내 작품만 보이도록 브라우저 탭마다 세션 ID 를 하나 만든다 (sessionStorage).
function sessionId() {
  let v = sessionStorage.getItem("session");
  if (!/^[0-9a-f]{32}$/.test(v || "")) {
    v = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
    sessionStorage.setItem("session", v);
  }
  return v;
}

function keyHeaders(json = true) {
  const h = { "X-Session": sessionId() };
  if (json) h["Content-Type"] = "application/json";
  const p = sessionStorage.getItem("provider"), k = sessionStorage.getItem("apiKey");
  if (p) h["X-LLM-Provider"] = p;
  if (k) h["X-LLM-Key"] = k;
  return h;
}

// 정적 재생 데모(허깅페이스 Static Space, 서버 없음): index.html 이 window.STATIC_DEMO 를 켜면
// 예시 작품·예시 대화만 JSON 파일에서 읽고, 나머지 기능은 쓰지 않는다.
const STATIC = !!window.STATIC_DEMO;
const STATIC_FILES = { "/api/demo": "data/demo_project.json", "/api/demo_session": "data/demo_session.json" };
const GITHUB = "https://github.com/Iremos/webnovel-planner";
const TRY_SELF = STATIC ? `직접 해 보려면 <a href="${GITHUB}#빠르게-써-보기" target="_blank" rel="noopener">GitHub에서 받아</a> 내 키로 로컬에서 실행하세요.`
  : "직접 해 보려면 <b>새 작품</b>을 누르세요 (키 설정 필요).";

async function staticApi(method, url) {
  if (url === "/api/config") return { static: true };
  if (url === "/api/projects" && method === "GET") return [];
  if (!STATIC_FILES[url]) throw new Error("정적 데모에서는 예시 대화와 예시 작품만 볼 수 있습니다.");
  const r = await fetch(STATIC_FILES[url]);
  if (!r.ok) throw new Error(r.statusText);
  return r.json();
}

async function api(method, url, body) {
  if (STATIC) return staticApi(method, url);
  const r = await fetch(url, { method, headers: keyHeaders(), body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail; } catch {}
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r.json();
}

// ---------------------------------------------------------------- 바뀐 칸 찾기

function leaves(v, path = "", out = {}) {
  if (v && typeof v === "object") {
    const entries = Array.isArray(v) ? v.map((x, i) => [`${path}[${i}]`, x]) : Object.entries(v).map(([k, x]) => [path ? `${path}.${k}` : k, x]);
    if (!entries.length) out[path] = JSON.stringify(v);
    for (const [p, x] of entries) leaves(x, p, out);
  } else out[path] = JSON.stringify(v);
  return out;
}

function changedPaths(before, after) {
  if (!before) return [];
  const skip = ["locks", "author_memory", "stage_reports", "imported"];
  const a = {}, b = {};
  for (const k of Object.keys(after || {})) if (!skip.includes(k)) { leaves(before[k], k, a); leaves(after[k], k, b); }
  const out = [];
  for (const p of new Set([...Object.keys(a), ...Object.keys(b)])) if (a[p] !== b[p]) out.push(p);
  return out;
}

function flash(paths) {
  if (!paths.length) return;
  let first = null;
  document.querySelectorAll("#board [data-path]").forEach((el) => {
    const p = el.dataset.path;
    if (paths.some((c) => c === p || c.startsWith(p + ".") || c.startsWith(p + "["))) {
      el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash");
      if (!first && !el.classList.contains("card")) first = el;
    }
  });
  if (first) first.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

// ---------------------------------------------------------------- 보드

function locked(path) {
  return (S.bible?.locks || []).some((l) => l === path || path.startsWith(l + ".") || path.startsWith(l + "["));
}

function renderBoard() {
  const b = S.bible, c = S.comp;
  if (!b) return;
  const st = b.settings || {};
  $("#bTitle").textContent = st.title || "";
  $("#bMeta").innerHTML = `${esc(st.genre)} · ${esc(st.target_episodes)}화 · ${esc(cut(st.idea, 80))}` +
    ((st.must_keep || []).length ? `<div class="keeps" data-path="settings.must_keep">${st.must_keep.map((k, i) =>
      `<span class="keep" data-path="settings.must_keep[${i}]" title="${esc(k)}">필수 · ${esc(cut(k, 34))}</span>`).join("")}</div>` : "");
  const prog = c ? c.progress : 0;
  $("#progressBar").style.width = prog + "%";
  $("#progressText").textContent = `구체화 ${prog}%`;
  $("#stageChips").innerHTML = (c?.stages || []).map((s) =>
    `<span class="chip ${s.status === "확정" ? "done" : s.status === "제안 대기" ? "wait" : ""}" data-path="${KEYS[s.stage]}">${s.stage}. ${esc(STAGE_NAMES[s.stage])} <i>${esc(s.status)}</i></span>`).join("");

  // 셀링포인트 · 로그라인
  const sp = b.selling_point, lg = b.logline;
  $("#spBox").innerHTML = sp || lg ? `
    ${sp ? `<div class="headline" data-path="selling_point.headline">${esc(sp.headline)}</div>
      <div class="kv" data-path="selling_point.core_fantasy"><b>핵심 판타지</b> ${esc(sp.core_fantasy)}</div>
      <div class="tags" data-path="selling_point.tropes">${(sp.tropes || []).map((t) => `<span>${esc(t)}</span>`).join("")}</div>` : ""}
    ${lg ? `<div class="kv logline" data-path="logline.logline"><b>로그라인</b> ${esc(lg.logline)}</div>` : ""}`
    : `<div class="empty-slot">아직 비어 있습니다. 왼쪽에서 셀링포인트 제안을 받아 보세요.</div>`;

  // 인물
  const cast = b.cast;
  const sheets = [];
  if (cast) {
    if (cast.protagonist) sheets.push(["cast.protagonist", cast.protagonist, "주인공"]);
    (cast.antagonists || []).forEach((a, i) => sheets.push([`cast.antagonists[${i}]`, a, "반동인물"]));
    (cast.supporting || []).forEach((a, i) => sheets.push([`cast.supporting[${i}]`, a, "조연"]));
  }
  const missing = c?.missing_sheets || [];
  $("#castBox").innerHTML = sheets.map(([p, ch, role]) => {
    const name = (ch.name || "").split(" ")[0];
    const on = S.focus === `character:${name}` ? " on" : "";
    return `<button class="person ${role === "반동인물" ? "ant" : role === "주인공" ? "pro" : ""}${on}" data-path="${p}" data-focus="character:${esc(name)}">
      <span class="role">${role}${locked(p) || (b.locks || []).some((l) => l.startsWith(p + ".")) ? " · 작가 칸 잠김" : ""}</span>
      <b>${esc(ch.name)}</b><span class="concept">${esc(cut(ch.concept_line || ch.personality, 70))}</span>
      ${ch.webnovel?.growth_arc ? `<span class="arc">${esc(cut(ch.webnovel.growth_arc, 60))}</span>` : ""}
      ${ch.first_entrance ? `<span class="entr" data-path="${p}.first_entrance">첫 등장 ${esc(ch.first_entrance.episodes || "")} · ${esc(cut(ch.first_entrance.how || ch.first_entrance.goal_now, 50))}</span>` : ""}</button>`;
  }).join("") + missing.map((m) =>
    `<button class="person missing ${m.antagonist ? "ant" : ""}" data-focus="character:${esc(m.name)}">
      <span class="role">${m.antagonist ? "반동인물" : "인물"} · 시트 없음</span><b>${esc(m.name)}</b>
      <span class="concept">${esc(m.beat_name)} 장에 처음 나옵니다</span></button>`).join("")
    || `<div class="empty-slot">3단계에서 인물 설계를 고르면 카드가 생깁니다.</div>`;

  renderTimeline();
  renderEpisodes();

  // 시놉시스
  const syn = b.synopsis;
  $("#synBox").innerHTML = syn ? `<div class="syn">${["gi", "seung", "jeon", "gyeol"].map((k, i) =>
    `<div data-path="synopsis.${k}"><b>${"기승전결"[i]}</b><p>${esc(syn[k])}</p></div>`).join("")}</div>`
    : `<div class="empty-slot">4단계에서 채워집니다.</div>`;
}

function renderTimeline() {
  const b = S.bible, total = +(b.settings?.target_episodes || 300);
  const beats = b.structure?.beats || [];
  const eps = S.comp?.episodes || [];
  $("#tlTitle").firstChild.textContent = `${total}화 타임라인 `;
  if (!beats.length && !eps.length) { $("#timeline").innerHTML = `<div class="empty-slot">5단계(15단계 장)와 6단계(파트)가 정해지면 ${total}화 위에 그려집니다.</div>`; return; }
  const x = (ep) => ((ep - 1) / total) * 100;
  const acts = b.structure?.acts || [];
  // 장: 막 경계를 몰라도 되게 순서대로 색을 돌린다(같은 막의 장끼리는 같은 색)
  const actOf = (i) => Math.min(acts.length ? Math.floor(i / Math.ceil(beats.length / acts.length)) : 0, ACT_COLOR.length - 1);
  const focusBeat = S.focus.startsWith("beat:") ? +S.focus.slice(5) : null;
  const beatRow = beats.map((bt, i) => {
    const w = Math.max(x(bt.end_ep + 1) - x(bt.start_ep), 0.8);
    return `<button class="beat${focusBeat === i ? " on" : ""}" data-path="structure.beats[${i}]" data-focus="beat:${i}" data-beat="${i}"
      style="left:${x(bt.start_ep)}%;width:${w}%;background:${ACT_COLOR[actOf(i)]}" title="${esc(bt.name)} (${bt.start_ep}~${bt.end_ep}화)"></button>`;
  }).join("");
  // 파트: 에피소드 범위로
  const parts = {};
  eps.forEach((e) => { const p = parts[e.part] || (parts[e.part] = { s: e.start, e: e.end }); p.s = Math.min(p.s, e.start); p.e = Math.max(p.e, e.end); });
  const partRow = Object.entries(parts).map(([t, p], i) =>
    `<div class="pband" style="left:${x(p.s)}%;width:${Math.max(x(p.e + 1) - x(p.s), 0.8)}%" title="${esc(t)} (${p.s}~${p.e}화)"><span>${esc(cut(t.replace(/^파트\s*\d+\s*:\s*/, ""), 14))}</span></div>`).join("");
  const epRow = eps.map((e) =>
    `<button class="eptick ${e.planned ? "planned" : ""}${S.focus === "episode:" + e.start + "-" + e.end ? " on" : ""}" data-focus="episode:${e.start}-${e.end}"
      data-path="episode_plans.${e.key}" style="left:${x(e.start)}%;width:${Math.max(x(e.end + 1) - x(e.start), 0.5)}%" title="${e.start}~${e.end}화 ${esc(e.subtitle)}"></button>`).join("");
  const ticks = [1, ...Array.from({ length: Math.floor(total / 50) }, (_, i) => (i + 1) * 50)].filter((t) => t <= total)
    .map((t) => `<span class="tick" style="left:${x(t)}%">${t}</span>`).join("");
  $("#timeline").innerHTML = `<div class="tl"><div class="lane-label">장</div><div class="lane">${beatRow}</div>
    <div class="lane-label">파트</div><div class="lane parts">${partRow}</div>
    <div class="lane-label">에피소드</div><div class="lane eps">${epRow}</div>
    <div class="lane-label"></div><div class="lane axis">${ticks}</div></div>`;
  $("#timeline").querySelectorAll(".beat").forEach((el) => el.addEventListener("mouseenter", () => {
    const bt = beats[+el.dataset.beat];
    $("#beatInfo").innerHTML = `<b>${esc(bt.name)}</b> ${bt.start_ep}~${bt.end_ep}화 · ${esc(bt.summary)}${bt.antagonist_role ? ` <span class="ant-role">반동: ${esc(bt.antagonist_role)}</span>` : ""}`;
  }));
  const fb = focusBeat ?? (S.focus.startsWith("episode:") ? beats.findIndex((bt) => { const s = +S.focus.slice(8).split("-")[0]; return bt.start_ep <= s && s <= Math.max(bt.end_ep, bt.start_ep); }) : -1);
  if (fb != null && fb >= 0 && beats[fb]) {
    const bt = beats[fb];
    $("#beatInfo").innerHTML = `<b>${esc(bt.name)}</b> ${bt.start_ep}~${bt.end_ep}화 · ${esc(bt.summary)}${bt.antagonist_role ? ` <span class="ant-role">반동: ${esc(bt.antagonist_role)}</span>` : ""}`;
  } else if (!$("#beatInfo").innerHTML) $("#beatInfo").textContent = "장 위에 마우스를 올리면 요약이 보입니다.";
}

function planOf(e) {
  const plans = S.bible.episode_plans || {};
  if (plans[e.key]) return { plan: plans[e.key], path: `episode_plans.${e.key}` };
  const op = S.bible.opening;
  if (op && e.end <= 6) {
    const chs = (op.chapters || []).filter((c) => e.start <= c.ep && c.ep <= e.end);
    if (chs.length) return { plan: { events: op.events, chapters: chs }, path: "opening" };
  }
  return null;
}

function renderEpisodes() {
  const eps = S.comp?.episodes || [];
  if (!eps.length) { $("#epBox").innerHTML = `<div class="empty-slot">6단계에서 파트·에피소드가 정해지면 여기에 카드로 나옵니다.</div>`; return; }
  const reports = S.bible.stage_reports || {};
  let html = "", part = null;
  for (const e of eps) {
    if (e.part !== part) { html += `${part === null ? "" : "</div>"}<h4 class="part-title">${esc(e.part)}</h4><div class="eps">`; part = e.part; }
    const open = S.focus === `episode:${e.start}-${e.end}`;
    const p = planOf(e);
    const rep = reports[`episode_plans.${e.key}`] || (p?.path === "opening" ? reports.opening : null);
    const fails = (rep || []).filter((v) => !v.passed && ["HOOK-1", "CONC-1", "EP-2", "NO-PROSE"].includes(v.rule_id));
    html += `<div class="ep ${p ? "planned" : ""} ${open ? "open" : ""}" data-path="${p ? p.path === "opening" ? "opening" : p.path : e.path}">
      <button class="ep-head" data-focus="episode:${e.start}-${e.end}">
        <span class="eprange">${e.start}~${e.end}화</span><b>${esc(e.subtitle)}</b>
        <span class="badge ${p ? (fails.length ? "fail" : "pass") : "none"}">${p ? (fails.length ? `기승전결 · 검수 ${fails.length}건` : "기승전결 있음") : "요약만"}</span>
      </button>
      <div class="ep-sum">${esc(open ? e.summary : cut(e.summary, 90))}</div>
      ${open ? planHtml(p, fails) : ""}</div>`;
  }
  $("#epBox").innerHTML = html + "</div>";
}

function planHtml(p, fails) {
  if (!p) return `<div class="plan empty-slot">아직 기승전결이 없습니다. 왼쪽 선택지에서 같이 짜기를 누르거나, 원하는 전개를 적어 보내세요.</div>`;
  const pl = p.plan;
  return `<div class="plan">
    ${fails.length ? `<div class="fails">${fails.map((v) => `<span class="badge fail" title="${esc(v.reason)}">${v.rule_id}</span> ${esc(cut(v.reason, 90))}`).join("<br>")}</div>` : ""}
    <div class="events">${(pl.events || []).map((ev) => `<div><span class="st">${esc(ev.role_in_subpart)}</span> ${esc(ev.summary)}</div>`).join("")}</div>
    ${(pl.chapters || []).map((ch) => `<div class="chapter"><b>${ch.ep}화</b>
      <ol>${(ch.scenes || []).map((s) => `<li><span class="st">${esc(s.stage)}</span> ${esc(s.summary)}</li>`).join("")}</ol>
      <div class="cutp">끊는 지점 · ${esc(ch.cut_point)}</div></div>`).join("")}
    ${p.path === "opening" ? `<div class="muted small">초반 6화는 7단계 결과입니다.</div>` : ""}</div>`;
}

// ---------------------------------------------------------------- 대화

function addMsg(role, html, cls = "") {
  const d = document.createElement("div");
  d.className = `msg ${role} ${cls}`;
  d.innerHTML = html;
  $("#log").appendChild(d);
  d.scrollIntoView({ behavior: "smooth", block: "end" });
  return d;
}

function thinking(text) {
  return addMsg("agent", `<span class="dots"><i></i><i></i><i></i></span> ${esc(text)}`, "thinking");
}

function proposalHtml(stage, prop) {
  const opts = prop.options || [];
  const sum = (o) => {
    switch (+stage) {
      case 1: return `<b>${esc(o.headline)}</b><br>${esc(cut(o.core_fantasy, 140))}`;
      case 2: return `<b>${esc(cut(o.logline, 160))}</b>`;
      case 3: return `주인공 <b>${esc(o.protagonist?.name)}</b> · ${esc(cut(o.protagonist?.concept_line, 70))}<br>반동 ${(o.antagonists || []).map((a) => esc(a.name)).join(", ")} · 조연 ${(o.supporting || []).map((a) => esc(a.name)).join(", ")}`;
      case 4: return ["gi", "seung", "jeon", "gyeol"].map((k, i) => `<b>${"기승전결"[i]}</b> ${esc(cut(o[k], 70))}`).join("<br>");
      case 5: return (o.beats || []).slice(0, 5).map((b) => `${esc(b.name)} ${b.start_ep}~${b.end_ep}화`).join(" · ") + " …";
      case 6: return (o.parts || []).map((p) => esc(p.title)).join("<br>");
      case 7: return `<b>${esc(o.subpart_title)}</b><br>${(o.chapters || []).map((c) => `${c.ep}화 끊기: ${esc(cut(c.cut_point, 50))}`).join("<br>")}`;
    }
    return "";
  };
  return `<div class="proposal">${opts.map((o, i) => {
    const rep = prop.reports?.[i] || [];
    const bad = rep.filter((v) => !v.passed);
    return `<div class="popt"><div class="pno">${opts.length > 1 ? `${i + 1}안` : "제안"} <span class="badge ${bad.length ? "fail" : "pass"}" title="${esc(bad.map((v) => v.rule_id + ": " + v.reason).join("\n"))}">${bad.length ? `규칙 위반 ${bad.length}` : `규칙 ${rep.length}개 통과`}</span></div>${sum(o)}</div>`;
  }).join("")}${prop.revisions ? `<div class="muted small">검수에서 걸려 ${prop.revisions}번 다시 제안한 결과입니다.</div>` : ""}</div>`;
}

function renderTurn(turn, { replay = false, chosen = null } = {}) {
  const d = addMsg("agent", `<div class="text">${esc(turn.message)}</div>
    <div class="opts">${turn.options.map((o, i) => `<button class="opt ${chosen === i ? "chosen" : ""}" data-i="${i}" ${replay ? "disabled" : ""}>
      <b>${esc(o.label)}</b><span>${esc(o.why)}</span><em>${actionName(o)}</em></button>`).join("")}</div>
    ${turn.questions.map((q, i) => `<form class="q" data-i="${i}"><label>${esc(q.question)}</label>
      <div class="row"><input placeholder="${esc(q.example)}" ${replay ? "disabled" : ""}><button ${replay ? "disabled" : ""}>넣기</button></div>
      <span class="muted small">→ ${esc(q.path)} (작가 칸으로 잠금)</span></form>`).join("")}
    <div class="src muted small">${turn.source === "rule" ? "코드 안내 (키 없이 완성도만으로)" : "안내 에이전트"}</div>`, "turn");
  if (replay) return d;
  d.querySelectorAll(".opt").forEach((btn) => btn.addEventListener("click", () => {
    if (S.busy) return;
    d.querySelectorAll(".opt").forEach((x) => (x.disabled = true));
    btn.classList.add("chosen");
    runOption(turn.options[+btn.dataset.i]);
  }));
  d.querySelectorAll("form.q").forEach((f) => f.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const q = turn.questions[+f.dataset.i], v = $("input", f).value.trim();
    if (!v || S.busy) return;
    $("input", f).disabled = true; $("button", f).disabled = true;
    addMsg("author", esc(v));
    S.history.push({ role: "author", text: v });
    await act(() => api("PATCH", `/api/projects/${S.pid}/bible`, { path: q.path, value: v, lock: true }), `${q.path} 에 넣고 잠갔습니다.`);
  }));
  return d;
}

function actionName(o) {
  return { propose: `${o.stage}단계 제안 요청`, choose: `${o.stage}단계 확정`, edit: "수정 에이전트", set: "작가 칸에 저장", none: "" }[o.action] || "";
}

async function refresh() {
  const d = await api("GET", `/api/projects/${S.pid}`);
  const before = S.bible;
  S.bible = d.bible; S.pending = d.pending;
  return before;
}

// 동작 하나를 실행하고, 바뀐 칸을 강조하고, 다음 안내를 받는다
async function act(fn, doneText) {
  S.busy = true;
  const t = thinking("작업 중…");
  try {
    const out = await fn();
    t.remove();
    const before = await refresh();
    await askGuide("", S.focus, { before, doneText: typeof doneText === "function" ? doneText(out) : doneText });
  } catch (e) {
    t.remove();
    addMsg("agent", `<b>멈췄습니다.</b> ${esc(e.message)}${/키/.test(e.message) ? ` <button class="ghost small" onclick="document.getElementById('keyBtn').click()">키 설정</button>` : ""}`, "error");
  } finally { S.busy = false; }
}

function runOption(o) {
  addMsg("author", esc(o.label), "click");
  S.history.push({ role: "author", text: o.label });
  const base = `/api/projects/${S.pid}`;
  if (o.action === "propose")
    return act(() => api("POST", `${base}/stages/${o.stage}/propose`, { feedback: o.feedback || "" }),
      (p) => ({ html: `${o.stage}단계 ${STAGE_NAMES[o.stage]} 제안이 왔습니다.` + proposalHtml(o.stage, p) }));
  if (o.action === "choose")
    return act(() => api("POST", `${base}/stages/${o.stage}/choose`, { option: o.option_index }), `${o.stage}단계 ${STAGE_NAMES[o.stage]}를 ${o.option_index + 1}안으로 확정했습니다.`);
  if (o.action === "edit")
    return act(() => api("POST", `${base}/edit`, { request: o.request }), (r) => ({ html: editHtml(r) }));
  if (o.action === "set")
    return act(() => api("PATCH", `${base}/bible`, { path: o.path, value: o.value, lock: true }), `${o.path} 에 넣고 잠갔습니다.`);
}

function editHtml(r) {
  const checks = Object.entries(r.checks || {}).map(([k, vs]) =>
    `<div class="badges">${esc(k)} ${vs.map((v) => `<span class="badge ${v.passed ? "pass" : v.severity === "warn" ? "warn" : "fail"}" title="${esc(v.reason)}">${v.rule_id}</span>`).join("")}</div>`).join("");
  return `<div class="text">${esc(r.summary ?? r.message)}</div>${checks}${(r.restored || []).length ? `<div class="muted small">${esc(r.restored.join(" / "))}</div>` : ""}`;
}

async function askGuide(userInput = "", focus = "", { before = null, doneText = "" } = {}) {
  if (doneText) addMsg("agent", typeof doneText === "string" ? esc(doneText) : doneText.html, "done");
  const t = thinking("다음 할 일을 정리하는 중…");
  try {
    const r = await api("POST", `/api/projects/${S.pid}/guide`, { user_input: userInput, focus, history: S.history.slice(-8) });
    t.remove();
    S.comp = r.completeness;
    renderBoard();
    flash(changedPaths(before, S.bible));
    renderTurn(r.turn);
    S.history.push({ role: "agent", text: r.turn.message });
  } catch (e) {
    t.remove();
    addMsg("agent", `안내를 받지 못했습니다: ${esc(e.message)}`, "error");
  }
}

function setFocus(f, announce = true) {
  S.focus = S.focus === f ? "" : f;
  renderBoard();
  updateFocusChip();
  if (S.replay || S.readonly || !S.focus || !announce) return;
  const label = focusLabel(S.focus);
  addMsg("author", `<span class="muted">보드에서 누름 ·</span> ${esc(label)}`, "click");
  S.history.push({ role: "author", text: `${label}을(를) 눌렀습니다` });
  if (!S.busy) askGuide("", S.focus);
}

function focusLabel(f) {
  if (f.startsWith("episode:")) {
    const e = (S.comp?.episodes || []).find((x) => "episode:" + x.start + "-" + x.end === f);
    return e ? `${e.start}~${e.end}화 '${e.subtitle}'` : f;
  }
  if (f.startsWith("beat:")) return `15단계 장 '${S.bible.structure?.beats?.[+f.slice(5)]?.name}'`;
  if (f.startsWith("character:")) return `인물 ${f.slice(10)}`;
  return f;
}

function updateFocusChip() {
  const c = $("#focusChip");
  c.hidden = !S.focus;
  c.innerHTML = S.focus ? `보고 있는 곳: <b>${esc(focusLabel(S.focus))}</b> <button type="button" class="ghost small">해제</button>` : "";
  if (S.focus) $("button", c).onclick = () => { S.focus = ""; renderBoard(); updateFocusChip(); };
}

// ---------------------------------------------------------------- 작품 열기·만들기

async function openProject(pid) {
  if (pid === DEMO_ID) return openDemo();
  stopReplay();
  S = { ...S, pid, bible: null, pending: {}, comp: null, focus: "", history: [], readonly: false };
  sessionStorage.setItem("pid", pid);
  $("#start").hidden = true; $("#work").hidden = false; $("#uploadBtn").hidden = false;
  $("#log").innerHTML = ""; setComposer(true);
  await refresh();
  addMsg("agent", `<b>${esc(S.bible.settings.title)}</b>을(를) 열었습니다.`, "done");
  await askGuide();
}

// 예시 작품: 미리 돌려 둔 방통 기획. 파일에서 읽기만 하므로 모든 방문자에게 읽기 전용이다.
const DEMO_ID = "__demo__";

async function openDemo() {
  stopReplay();
  let d;
  try { d = await api("GET", "/api/demo"); } catch (e) { alert("예시 작품이 없습니다: " + e.message); return; }
  S = { ...S, pid: null, bible: d.bible, pending: d.pending || {}, comp: d.completeness, focus: "", history: [], readonly: true };
  $("#start").hidden = true; $("#work").hidden = false; $("#uploadBtn").hidden = true;
  $("#projectSel").value = DEMO_ID;
  $("#log").innerHTML = ""; setComposer(false, STATIC ? "예시 작품은 읽기 전용입니다. 직접 해 보려면 GitHub에서 받아 로컬에서 실행하세요." : "예시 작품은 읽기 전용입니다. 직접 해 보려면 새 작품을 만드세요.");
  renderBoard(); updateFocusChip();
  addMsg("agent", `<b>예시 작품 (읽기 전용)</b> · 「${esc(d.bible.settings.title)}」. 작가 자료(캐릭터 시트 22명, 메모, 0~2화 원고)를 넣고 1~7단계를 돌린 결과입니다. 보드의 장·에피소드·인물을 눌러 살펴보세요. ${STATIC ? TRY_SELF : "고치거나 이어서 쓰려면 <b>새 작품</b>을 만드세요."}`, "done");
}

async function listProjects(select) {
  const ps = await api("GET", "/api/projects");
  $("#projectSel").innerHTML = `<option value="">작품 고르기</option><option value="${DEMO_ID}">예시 · 삼국지 방통 (읽기 전용)</option>` +
    ps.map((p) => `<option value="${p.id}">${esc(p.title)}</option>`).join("");
  if (select) $("#projectSel").value = select;
  return ps;
}

function showStart() {
  stopReplay();
  $("#work").hidden = true; $("#start").hidden = false;
  $("#projectSel").value = "";
}

// ---------------------------------------------------------------- 예시 대화 재생

async function startReplay() {
  let d;
  try { d = await api("GET", "/api/demo_session"); } catch (e) { alert("예시 대화가 없습니다: " + e.message); return; }
  S = { ...S, pid: null, bible: null, pending: {}, comp: null, focus: "", history: [], readonly: false, replay: { events: d.events, i: 0, timer: null, meta: d.meta } };
  $("#start").hidden = true; $("#work").hidden = false; $("#replayBar").hidden = false; $("#uploadBtn").hidden = true;
  $("#log").innerHTML = ""; setComposer(false);
  $("#projectSel").value = "";
  const m = d.meta || {};
  addMsg("agent", `<b>예시 대화 재생</b> · 기록 당시 ${esc(m.provider)} ${esc(m.model)}${m.thinking ? ` (thinking ${esc(m.thinking)})` : ""}, ${Math.round((m.seconds || 0) / 60)}분. 작가 역할은 미리 정한 입력으로 대신했습니다. 키 없이 그대로 다시 보여 줍니다.`, "done");
  stepReplay();
}

function stepReplay() {
  const R = S.replay;
  if (!R || R.i >= R.events.length) { replayDone(); return false; }
  const e = R.events[R.i++];
  $("#replayInfo").textContent = `예시 대화 ${R.i}/${R.events.length}`;
  if (e.kind === "start") {
    S.bible = e.bible; S.pending = e.pending;
    addMsg("author", `<span class="muted">시작 ·</span> ${esc(e.settings.title)} / ${esc(e.settings.genre)} / ${esc(e.settings.idea)}`);
    S.comp = null; renderBoard();
  } else if (e.kind === "guide") {
    S.comp = e.completeness; S.focus = e.focus || S.focus;
    renderBoard(); updateFocusChip();
    // 다음에 작가가 누른 선택지를 표시
    let chosen = null;
    for (let j = R.i; j < R.events.length && R.events[j].kind !== "guide"; j++)
      if (R.events[j].kind === "author" && R.events[j].how === "click") { chosen = e.turn.options.findIndex((o) => o.label === R.events[j].text); break; }
    renderTurn(e.turn, { replay: true, chosen: chosen >= 0 ? chosen : null });
  } else if (e.kind === "author") {
    if (e.how === "focus") { S.focus = e.focus; renderBoard(); updateFocusChip(); }
    addMsg("author", (e.how === "focus" ? `<span class="muted">보드에서 누름 ·</span> ` : e.how === "answer" ? `<span class="muted">답 ·</span> ` : "") + esc(e.text), e.how === "click" ? "click" : "");
  } else if (e.kind === "result") {
    const before = S.bible;
    S.bible = e.bible; S.pending = e.pending;
    let html;
    if (e.error) html = `<b>멈췄습니다.</b> ${esc(e.summary)}`;
    else if (e.action === "propose") {
      const stage = Object.keys(e.pending).map(Number).filter((s) => !S.bible[KEYS[s]]).sort()[0];
      html = esc(e.summary) + (stage ? proposalHtml(stage, e.pending[stage]) : "");
    } else if (e.action === "edit") html = editHtml(e);
    else html = esc(e.summary);
    addMsg("agent", html + (e.seconds ? `<div class="muted small">${e.seconds}초</div>` : ""), e.error ? "error" : "done");
    renderBoard();
    flash(changedPaths(before, S.bible));
  }
  return true;
}

function replayDone() {
  stopAuto();
  if (S.replay && !S.replay.doneShown) {
    S.replay.doneShown = true;
    addMsg("agent", `예시 대화가 끝났습니다. 보드의 에피소드·인물·장을 눌러 결과를 살펴보세요. ${TRY_SELF}`, "done");
  }
}

function stopAuto() {
  if (S.replay?.timer) { clearInterval(S.replay.timer); S.replay.timer = null; $("#rpAuto").textContent = "자동 재생"; }
}

function stopReplay() {
  stopAuto();
  S.replay = null;
  $("#replayBar").hidden = true;
}

function setComposer(on, offText = STATIC ? "예시 대화 재생 중입니다. 직접 해 보려면 GitHub에서 받아 로컬에서 실행하세요." : "예시 대화 재생 중입니다. 직접 해 보려면 새 작품을 만드세요.") {
  $("#say").disabled = !on; $("#sendBtn").disabled = !on;
  $("#say").placeholder = on ? "하고 싶은 말, 넣고 싶은 설정, 고칠 점… (Enter 보내기, Shift+Enter 줄바꿈)" : offText;
}

// ---------------------------------------------------------------- 자료 올리기 (hwp·txt·md, 파일당 5MB)

const UPLOAD_EXT = /\.(hwp|txt|md)$/i;
const UPLOAD_MAX = 5 * 1024 * 1024;

function hasKey() {
  return !!sessionStorage.getItem("apiKey") || CONFIG.mock ||
    !!(CONFIG.server_key || {})[sessionStorage.getItem("provider") || (CONFIG.public ? "gemini" : "claude")];
}

function checkFiles(files) {
  const bad = files.filter((f) => !UPLOAD_EXT.test(f.name));
  const big = files.filter((f) => f.size > UPLOAD_MAX);
  if (bad.length) return `hwp, txt, md 파일만 올릴 수 있습니다: ${bad.map((f) => f.name).join(", ")}`;
  if (big.length) return `파일당 5MB 까지입니다: ${big.map((f) => f.name).join(", ")}`;
  return "";
}

async function uploadFiles(files) {
  files = [...files];
  if (!files.length || !S.pid) return;
  const err = checkFiles(files);
  if (err) { addMsg("agent", esc(err), "error"); return; }
  if (!hasKey()) {
    addMsg("agent", `자료에서 설정을 뽑으려면 키가 필요합니다. <button class="ghost small" onclick="document.getElementById('keyBtn').click()">키 설정</button> 뒤 다시 올려 주세요.`, "error");
    return;
  }
  addMsg("author", `<span class="muted">자료 올림 ·</span> ${esc(files.map((f) => f.name).join(", "))}`, "click");
  S.history.push({ role: "author", text: `자료 ${files.length}개를 올렸습니다` });
  const fd = new FormData();
  files.forEach((f) => fd.append("files", f));
  await act(async () => {
    const r = await fetch(`/api/projects/${S.pid}/import`, { method: "POST", headers: keyHeaders(false), body: fd });
    if (!r.ok) {
      let msg = r.statusText;
      try { msg = (await r.json()).detail; } catch {}
      throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    }
    return r.json();
  }, (r) => `자료 ${r.files.length}개를 가져왔습니다: 캐릭터 ${r.characters.length}명, 확정 설정 ${r.facts.length}개, 정할 것 ${r.open_questions.length}개.`);
}

// ---------------------------------------------------------------- 이벤트

$("#board").addEventListener("click", (ev) => {
  const el = ev.target.closest("[data-focus]");
  if (!el) return;
  if (S.replay || S.readonly) { S.focus = S.focus === el.dataset.focus ? "" : el.dataset.focus; renderBoard(); updateFocusChip(); return; }
  setFocus(el.dataset.focus);
});

$("#composer").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const v = $("#say").value.trim();
  if (!v || S.busy || !S.pid) return;
  $("#say").value = "";
  addMsg("author", esc(v));
  S.history.push({ role: "author", text: v });
  S.busy = true;
  askGuide(v, S.focus).finally(() => (S.busy = false));
});
$("#say").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); $("#composer").requestSubmit(); }
});

$("#startForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = new FormData(ev.target);
  const body = { title: f.get("title"), genre: f.get("genre"), idea: f.get("idea"), target_episodes: +f.get("target_episodes") || 300 };
  const files = [...($("#startFiles").files || [])];
  const err = checkFiles(files);
  if (err) { alert(err); return; }
  const { id } = await api("POST", "/api/projects", body);
  await listProjects(id);
  ev.target.reset();
  await openProject(id);
  if (files.length) await uploadFiles(files);
});

$("#projectSel").addEventListener("change", (ev) => ev.target.value ? openProject(ev.target.value) : showStart());
$("#newBtn").addEventListener("click", showStart);
$("#replayBtn").addEventListener("click", startReplay);
$("#startReplay").addEventListener("click", startReplay);
$("#rpNext").addEventListener("click", () => { stopAuto(); stepReplay(); });
$("#rpAuto").addEventListener("click", () => {
  if (S.replay?.timer) return stopAuto();
  $("#rpAuto").textContent = "멈춤";
  S.replay.timer = setInterval(() => { if (!stepReplay()) stopAuto(); }, 1800);
});
$("#rpEnd").addEventListener("click", () => { stopAuto(); while (stepReplay()); });
$("#rpExit").addEventListener("click", showStart);

let CONFIG = {};

$("#uploadBtn").addEventListener("click", () => $("#uploadInput").click());
$("#uploadInput").addEventListener("change", (ev) => { const fs = [...ev.target.files]; ev.target.value = ""; uploadFiles(fs); });
$("#startDemo").addEventListener("click", openDemo);

$("#keyBtn").addEventListener("click", () => {
  $("#provider").value = sessionStorage.getItem("provider") || (CONFIG.public ? "gemini" : "claude");
  $("#apiKey").value = sessionStorage.getItem("apiKey") || "";
  $("#keyDlg").showModal();
});
$("#keySave").addEventListener("click", () => {
  sessionStorage.setItem("provider", $("#provider").value);
  sessionStorage.setItem("apiKey", $("#apiKey").value.trim());
});

(async () => {
  try { CONFIG = await api("GET", "/api/config"); } catch {}
  if (STATIC) {
    document.body.classList.add("static");
    $("#staticNote").hidden = false;
  }
  if (CONFIG.public) {
    $("#publicNote").hidden = false;
    $("#keyPublicNote").hidden = false;
  }
  const ps = await listProjects();
  const last = sessionStorage.getItem("pid");
  if (location.hash === "#replay") startReplay();
  else if (last && ps.some((p) => p.id === last)) { $("#projectSel").value = last; openProject(last); }
  else showStart();
})();
