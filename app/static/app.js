const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

const STAGE_NAMES = { 0: "기존 자료 가져오기", 1: "셀링포인트", 2: "로그라인·전체 줄거리", 3: "인물 설계", 4: "시놉시스", 5: "5막·15단계 장", 6: "파트·에피소드", 7: "초반 6화" };
const KEYS = { 1: "selling_point", 2: "logline", 3: "cast", 4: "synopsis", 5: "structure", 6: "parts", 7: "opening" };
const LABEL = {
  headline: "한 줄", core_fantasy: "핵심 판타지", reader_payoffs: "사이다·보상 포인트", tropes: "장르 문법", differentiator: "차별점", target_reader: "주 독자", why: "근거",
  logline: "로그라인", full_plot: "전체 줄거리",
  protagonist: "주인공", antagonists: "반동인물", supporting: "조연", relations: "관계표",
  role: "역할", archetype: "유형", name: "이름", gender: "성별", age_outer: "나이(외향)", age_inner: "나이(내면)", appearance: "외모", personality: "성격",
  concept_line: "컨셉 한줄", speech_style: "말투", backstory: "배경", event: "사건", explains: "원인이 된 내면", inner: "내면 묘사",
  view_of_world: "세상을 보는 태도", view_of_self: "자신을 보는 태도", trauma: "트라우마", gap: "두 태도의 틈",
  conflict_with_world: "인물과 세계의 갈등", conflict_with_people: "인물과 인물의 갈등", with_name: "상대", incompatible_point: "양립 불가 지점",
  abilities: "특수 능력", gimmick: "기믹", social_relations: "사회관계", webnovel: "웹소설 포인트", cider_points: "사이다 포인트", charm_points: "매력 포인트", secrets: "비밀·떡밥", growth_arc: "성장 곡선",
  a: "인물 A", b: "인물 B", kind: "관계", note: "메모",
  gi: "기", seung: "승", jeon: "전", gyeol: "결",
  acts: "5막", beats: "15단계 장", summary: "요약", start_ep: "시작 화", end_ep: "끝 화", antagonist_role: "반동인물의 역할",
  parts: "파트", title: "제목", beats_covered: "덮는 장", subparts: "세부파트", episodes: "에피소드", subtitle: "소제목",
  subpart_title: "세부파트", events: "사건", no: "번호", role_in_subpart: "세부파트에서의 역할", chapters: "화", ep: "화", scenes: "장면", event_no: "사건", stage: "전개", cut_point: "끊는 지점",
};

let S = { pid: null, data: null, stage: 0, demo: false, config: null };

function keyHeaders() {
  const h = { "Content-Type": "application/json" };
  const p = sessionStorage.getItem("provider"), k = sessionStorage.getItem("apiKey");
  if (p) h["X-LLM-Provider"] = p;
  if (k) h["X-LLM-Key"] = k;
  return h;
}

async function api(method, url, body, isForm) {
  const headers = keyHeaders();
  if (isForm) delete headers["Content-Type"];
  const r = await fetch(url, { method, headers, body: isForm ? body : body ? JSON.stringify(body) : undefined });
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail; } catch {}
    throw new Error(msg);
  }
  return r.json();
}

async function busy(text, fn) {
  $("#busyText").textContent = text; $("#busy").hidden = false;
  try { return await fn(); } catch (e) { alert(e.message); } finally { $("#busy").hidden = true; }
}

// ---------------------------------------------------------------- 렌더링: 값 트리

function isLocked(path) {
  const locks = S.data?.bible?.locks || [];
  return locks.some((l) => path === l || path.startsWith(l + ".") || path.startsWith(l + "["));
}

function tree(v, path, editable) {
  if (v === null || v === undefined || v === "") return `<span class="muted">(비어 있음)</span>`;
  if (Array.isArray(v)) {
    if (v.every((x) => typeof x !== "object")) return leaf(v.join(" · "), path, editable, true);
    return v.map((x, i) => `<details open><summary>${esc(x.name || x.title || x.subtitle || (x.ep ? x.ep + "화" : "") || x.no || i + 1)}</summary><div class="group">${tree(x, `${path}[${i}]`, editable)}</div></details>`).join("");
  }
  if (typeof v === "object") {
    return Object.entries(v).map(([k, x]) => `<div class="k">${esc(LABEL[k] || k)}</div>${tree(x, path ? `${path}.${k}` : k, editable)}`).join("");
  }
  return leaf(v, path, editable, false);
}

function leaf(text, path, editable, isList) {
  const locked = isLocked(path);
  const cls = `v ${editable && !isList ? "edit" : ""} ${locked ? "locked" : ""}`;
  const lockUi = editable ? `<span class="lockbtn" data-lock="${esc(path)}" data-state="${locked ? 1 : 0}">${locked ? "잠김 · 풀기" : "잠그기"}</span>` : "";
  return `<div class="${cls}" ${editable && !isList ? `data-path="${esc(path)}"` : ""}>${esc(text)}${lockUi}</div>`;
}

function badges(report) {
  if (!report?.length) return "";
  const b = report.map((r) => {
    const c = r.passed ? "pass" : r.severity === "warn" ? "warn" : "fail";
    return `<span class="badge ${c}" title="${esc(r.reason)}">${esc(r.rule_id)}</span>`;
  }).join("");
  const bad = report.filter((r) => !r.passed);
  const list = bad.length ? `<ul class="reasons">${bad.map((r) => `<li class="${r.severity}">${esc(r.rule_id)}: ${esc(r.reason)}</li>`).join("")}</ul>` : "";
  return `<div class="badges">${b}</div>${list}`;
}

// ---------------------------------------------------------------- 화면

function renderStages() {
  const b = S.data?.bible;
  $("#stages").innerHTML = Object.entries(STAGE_NAMES).map(([n, name]) => {
    n = +n;
    const done = n === 0 ? !!b?.imported : !!b?.[KEYS[n]];
    const pending = !!S.data?.pending?.[n];
    return `<button class="st ${S.stage === n ? "on" : ""} ${done ? "done" : pending ? "pending" : ""}" data-stage="${n}"><span class="dot"></span>${n}. ${name}</button>`;
  }).join("");
}

function render() {
  renderStages();
  renderVersions();
  if (!S.data) return;
  const panel = $("#panel");
  const note = S.demo ? `<div class="readonly-note">예시 보기 모드: 미리 돌려둔 결과입니다. 직접 해보려면 '키 설정' 후 '새 작품'을 만드세요.</div>` : "";
  panel.innerHTML = note + (S.stage === 0 ? stage0() : stageN(S.stage));
}

function stage0() {
  const b = S.data.bible, imp = b.imported;
  const up = S.demo ? "" : `<div class="card"><h3>작가 자료 올리기</h3><p class="muted">캐릭터 시트(hwp), 메모(txt), 써둔 원고(hwp)를 올리면 이미 정해진 설정을 뽑고, 작가가 쓴 칸은 이후 단계에서 잠급니다.</p>
    <div class="row"><input type="file" id="files" multiple accept=".hwp,.txt,.md"><button id="importBtn">가져오기</button></div></div>`;
  const settings = `<div class="card"><h3>작품 설정</h3><div class="tree">${tree(b.settings, "settings", false)}</div></div>`;
  if (!imp) return up + settings;
  return up + settings + `
  <div class="card"><h3>자료에서 정리한 아이디어</h3><p>${esc(imp.idea_summary)}</p></div>
  <div class="card"><h3>이미 정해진 설정 ${imp.facts.length}개</h3><ul class="facts">${imp.facts.map((f) => `<li>${esc(f.statement)}<div class="ev">${esc(f.source)} · "${esc(f.evidence)}"</div></li>`).join("")}</ul></div>
  <div class="card"><h3>작가가 쓴 캐릭터 ${imp.characters.length}명 (채워진 칸은 잠김)</h3><div class="tree">${tree(imp.characters, "imported.characters", false)}</div></div>
  <div class="card"><h3>기획에서 정할 것</h3><ul>${imp.open_questions.map((q) => `<li>${esc(q)}</li>`).join("")}</ul></div>`;
}

function stageN(n) {
  const b = S.data.bible, key = KEYS[n], confirmed = b[key], prop = S.data.pending?.[n];
  let html = "";
  const ready = [...Array(n - 1).keys()].every((i) => b[KEYS[i + 1]]);
  if (!S.demo) {
    html += `<div class="card"><h3>${n}단계 ${STAGE_NAMES[n]}</h3>
      <textarea id="feedback" rows="2" placeholder="원하는 방향이나 고칠 점 (선택)"></textarea>
      <div class="row" style="margin-top:6px"><button id="proposeBtn" ${ready ? "" : "disabled"}>${prop || confirmed ? "다시 제안 받기" : "제안 받기"}</button>
      ${ready ? "" : `<span class="muted">앞 단계를 먼저 확정해 주세요</span>`}</div></div>`;
  }
  if (confirmed) {
    html += `<div class="card"><h3>확정된 결과</h3><p class="muted">값을 클릭하면 고칠 수 있고, 고친 칸은 잠겨서 에이전트가 바꾸지 않습니다.</p>
      ${badges(b.stage_reports?.[key])}<div class="tree">${tree(confirmed, key, !S.demo)}</div></div>`;
  }
  if (prop && !(S.demo && confirmed)) {
    const rev = prop.revisions ? ` · 검수 후 ${prop.revisions}번 고쳐서 냄` : "";
    html += `<div class="card"><h3>제안 ${prop.multi ? prop.options.length + "안" : ""}</h3><p class="muted">규칙 배지에 마우스를 올리면 판정 이유가 보입니다${rev}</p>
      <div class="options">${prop.options.map((o, i) => `
        <div class="card">${prop.multi ? `<h3>${i + 1}안</h3>` : ""}${badges(prop.reports[i])}
        <div class="tree">${tree(o, "", false)}</div>
        ${S.demo ? "" : n === 3 ? `<div class="row" style="margin-top:8px"><select id="antSel">${o.antagonists.map((a, j) => `<option value="${j}">${esc(a.name)} (${esc(a.archetype)})</option>`).join("")}<option value="">둘 다 남기기</option></select><button data-choose="${i}">이 안으로 확정</button></div>`
          : `<button data-choose="${i}" style="margin-top:8px">이 안으로 확정</button>`}
        </div>`).join("")}</div></div>`;
  }
  if (!confirmed && !prop) html += `<div class="empty">아직 제안이 없습니다.</div>`;
  return html;
}

function renderVersions() {
  $("#versions").innerHTML = (S.data?.versions || []).slice().reverse().map((v) => `<li>${esc(v.note)} <span>(${v.actor})</span></li>`).join("");
}

// ---------------------------------------------------------------- 동작

async function load(pid) {
  S.pid = pid; S.demo = false;
  S.data = await api("GET", `/api/projects/${pid}`);
  render();
}

async function refreshProjects(select) {
  const list = await api("GET", "/api/projects");
  $("#projectSel").innerHTML = `<option value="">작품 고르기</option>` + list.map((p) => `<option value="${p.id}">${esc(p.title)}</option>`).join("");
  if (select) $("#projectSel").value = select;
}

document.addEventListener("click", async (e) => {
  const t = e.target;
  if (t.dataset.stage !== undefined) { S.stage = +t.dataset.stage; render(); return; }
  if (t.id === "proposeBtn") {
    const fb = $("#feedback").value;
    await busy(`${S.stage}단계 제안을 만들고 작법 규칙으로 검수하는 중... (1~3분)`, async () => {
      await api("POST", `/api/projects/${S.pid}/stages/${S.stage}/propose`, { feedback: fb });
      await load(S.pid);
    });
  }
  if (t.dataset.choose !== undefined) {
    const body = { option: +t.dataset.choose };
    const sel = $("#antSel");
    if (S.stage === 3 && sel && sel.value !== "") body.antagonist = +sel.value;
    await busy("확정하는 중...", async () => {
      await api("POST", `/api/projects/${S.pid}/stages/${S.stage}/choose`, body);
      await load(S.pid);
      if (S.stage < 7) { S.stage += 1; render(); }
    });
  }
  if (t.dataset.lock !== undefined) {
    e.stopPropagation();
    await api("POST", `/api/projects/${S.pid}/lock`, { path: t.dataset.lock, locked: t.dataset.state !== "1" });
    await load(S.pid);
    return;
  }
  if (t.dataset.path !== undefined && !S.demo) {
    const cur = t.childNodes[0]?.textContent ?? "";
    const next = prompt("고칠 내용 (고친 칸은 잠깁니다)", cur);
    if (next !== null && next !== cur) {
      const v = /^-?\d+$/.test(next) ? +next : next;
      await api("PATCH", `/api/projects/${S.pid}/bible`, { path: t.dataset.path, value: v });
      await load(S.pid);
    }
  }
  if (t.id === "importBtn") {
    const files = $("#files").files;
    if (!files.length) return alert("파일을 골라주세요");
    const fd = new FormData();
    for (const f of files) fd.append("files", f);
    await busy("자료를 읽고 정해진 설정을 뽑는 중...", async () => {
      await api("POST", `/api/projects/${S.pid}/import`, fd, true);
      await load(S.pid);
    });
  }
  if (t.id === "editBtn") {
    if (S.demo || !S.pid) return alert("작품을 먼저 고르세요");
    const req = $("#editReq").value.trim();
    if (!req) return;
    await busy("수정 요청을 처리하는 중...", async () => {
      const r = await api("POST", `/api/projects/${S.pid}/edit`, { request: req });
      $("#editLog").innerHTML = `<p>${esc(r.message)}</p>` + r.steps.map((s) => `<div class="step">· ${esc(s.action.action)} ${esc(s.action.path || "")}: ${esc(String(s.result).slice(0, 80))}</div>`).join("");
      await load(S.pid);
    });
  }
});

$("#projectSel").addEventListener("change", (e) => e.target.value && load(e.target.value));
$("#keyBtn").onclick = () => {
  $("#provider").value = sessionStorage.getItem("provider") || "claude";
  $("#apiKey").value = sessionStorage.getItem("apiKey") || "";
  $("#keyDlg").showModal();
};
$("#keySave").onclick = () => {
  sessionStorage.setItem("provider", $("#provider").value);
  sessionStorage.setItem("apiKey", $("#apiKey").value.trim());
};
$("#newBtn").onclick = () => $("#newDlg").showModal();
$("#newForm").addEventListener("submit", async (e) => {
  if (e.submitter?.value !== "ok") return;
  const f = new FormData(e.target);
  const body = Object.fromEntries(f.entries());
  body.target_episodes = +body.target_episodes || 300;
  const r = await api("POST", "/api/projects", body);
  await refreshProjects(r.id);
  S.stage = 0;
  await load(r.id);
});
$("#demoBtn").onclick = async () => {
  await busy("예시를 불러오는 중...", async () => {
    S.data = await api("GET", "/api/demo");
    S.demo = true; S.pid = null; S.stage = 0;
    render();
  });
};

refreshProjects();
renderStages();
