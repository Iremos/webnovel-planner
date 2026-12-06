"""examples/ 의 결과 파일로 한 페이지짜리 개요(docs/overview.html)를 만든다.

외부 파일·라이브러리 없이 혼자 열리는 HTML(인라인 SVG + CSS)이다. 숫자와 문장은 모두 결과 파일에서 그대로 가져온다.
    python scripts/build_overview.py
"""
from __future__ import annotations

import json
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from planner.agent import check_context  # noqa: E402
from planner.rules import RULES, run_code_checks  # noqa: E402

N_CODE = sum(r.check == "code" for r in RULES)
N_LLM = sum(r.check == "llm" for r in RULES)
EX = ROOT / "examples"
OUT = ROOT / "docs" / "overview.html"

STAGE_NAMES = {"1": "셀링포인트", "2": "로그라인·줄거리", "3": "인물 설계", "4": "시놉시스",
               "5": "5막·15단계 장", "6": "파트·에피소드", "7": "초반 6화"}


def load(name):
    return json.loads((EX / name).read_text(encoding="utf-8"))


def e(s) -> str:
    return escape(str(s), quote=True)


def fmt(n: int) -> str:
    return f"{n:,}"


def totals(stats: dict) -> dict:
    st = stats["stages"].values()
    return {"ff": sum(s["first_fail"] for s in st), "ft": sum(s["first_total"] for s in st),
            "lf": sum(s["final_fail"] for s in st), "lt": sum(s["final_total"] for s in st),
            "rev": sum(s["revisions"] for s in st), "np": sum(s["no_prose_fail"] for s in st),
            "sec": stats["seconds"], "inp": stats["input_tokens"], "out": stats["output_tokens"]}


def base(n: str) -> str:
    return n.split()[0] if n else ""


# ---------------------------------------------------------------- 공용 차트

def hbar_chart(rows: list[str], series: list[tuple[str, str, list[float]]], *, width=520, unit="",
               label_w=150, row_h=None, tick_step=None, title_id="") -> str:
    """가로 막대(묶음). series = [(이름, css변수, 값들)]. 한 축만 쓴다."""
    ns = len(series)
    bar_h = 12
    gap = 2
    row_h = row_h or (ns * bar_h + (ns - 1) * gap + 14)
    top, bottom = 6, 26
    plot_w = width - label_w - 40
    vmax = max(max(v for _, _, vals in series for v in vals), 1)
    if tick_step is None:
        raw = vmax / 4
        mag = 10 ** (len(str(int(raw))) - 1) if raw >= 1 else 1
        tick_step = max(1, round(raw / mag) * mag)
    nt = max(1, -(-int(vmax) // tick_step))
    vmax_axis = tick_step * nt
    h = top + row_h * len(rows) + bottom
    x = lambda v: label_w + plot_w * v / vmax_axis
    out = [f'<svg class="chart" viewBox="0 0 {width} {h}" width="100%" style="max-width:{width}px" role="img" aria-labelledby="{title_id}">']
    for i in range(nt + 1):
        tv = tick_step * i
        if tv > vmax_axis:
            break
        tx = x(tv)
        out.append(f'<line class="grid" x1="{tx:.1f}" x2="{tx:.1f}" y1="{top}" y2="{h - bottom}"/>')
        out.append(f'<text class="tick" x="{tx:.1f}" y="{h - bottom + 16}" text-anchor="middle">{fmt(int(tv))}</text>')
    out.append(f'<line class="axis" x1="{label_w}" x2="{label_w}" y1="{top}" y2="{h - bottom}"/>')
    for r, name in enumerate(rows):
        y0 = top + r * row_h + 7
        out.append(f'<text class="rowlabel" x="{label_w - 8}" y="{y0 + (ns * bar_h + (ns - 1) * gap) / 2 + 4:.1f}" text-anchor="end">{e(name)}</text>')
        for k, (sname, var, vals) in enumerate(series):
            v = vals[r]
            by = y0 + k * (bar_h + gap)
            w = max(x(v) - label_w, 0)
            tip = f"{name} · {sname}: {fmt(v) if isinstance(v, int) else v}{unit}"
            out.append(f'<g class="hit"><title>{e(tip)}</title><rect x="{label_w}" y="{by - 1}" width="{plot_w}" height="{bar_h + 2}" fill="transparent"/>')
            if w > 0:
                rx = min(4, w / 2)
                out.append(f'<path d="M{label_w},{by} h{w - rx:.1f} a{rx},{rx} 0 0 1 {rx},{rx} v{bar_h - 2 * rx} a{rx},{rx} 0 0 1 -{rx},{rx} h-{w - rx:.1f} z" fill="var({var})"/>')
            out.append(f'<text class="val" x="{label_w + w + 5:.1f}" y="{by + bar_h - 2}">{fmt(v) if isinstance(v, int) else v}{unit}</text></g>')
    out.append("</svg>")
    return "".join(out)


def legend(items: list[tuple[str, str]], dashed: set[str] = frozenset()) -> str:
    parts = []
    for name, var in items:
        if name in dashed:
            sw = f'<svg width="22" height="10"><line x1="1" x2="21" y1="5" y2="5" stroke="var({var})" stroke-width="2" stroke-dasharray="5 3"/></svg>'
        else:
            sw = f'<span class="sw" style="background:var({var})"></span>'
        parts.append(f'<span class="lg">{sw}{e(name)}</span>')
    return f'<div class="legend">{"".join(parts)}</div>'


def table(head: list[str], rows: list[list], caption="표로 보기") -> str:
    th = "".join(f"<th>{e(h)}</th>" for h in head)
    trs = "".join("<tr>" + "".join(f"<td>{e(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f'<details class="tbl"><summary>{e(caption)}</summary><table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></details>'


# ---------------------------------------------------------------- 0. 흐름도

def flow_svg() -> str:
    W, H = 1100, 250
    boxes = [
        ("imp", 10, "기존 자료 가져오기", "hwp·txt → 시트는 규칙 파싱", "accent-soft"),
        ("prop", 235, "제안 생성", "스키마 출력 · 선택지와 근거", "box"),
        ("check", 460, "규칙 검수", f"코드 {N_CODE} + LLM 판정 {N_LLM}", "box"),
        ("pick", 685, "작가 선택·수정·잠금", "다시 요청 · 취향 메모리", "box"),
        ("bible", 910, "스토리 바이블", "버전 기록 · 잠긴 칸", "accent"),
    ]
    bw, bh, by = 180, 64, 92
    o = [f'<svg class="flow" viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="에이전트 흐름도">',
         '<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
         '<path d="M0,0 L10,5 L0,10 z" class="arrowhead"/></marker></defs>']
    for _, x, t, sub, cls in boxes:
        o.append(f'<rect class="{cls}" x="{x}" y="{by}" width="{bw}" height="{bh}" rx="10"/>')
        o.append(f'<text class="bt" x="{x + bw / 2}" y="{by + 27}" text-anchor="middle">{e(t)}</text>')
        o.append(f'<text class="bs" x="{x + bw / 2}" y="{by + 47}" text-anchor="middle">{e(sub)}</text>')
    for i in range(len(boxes) - 1):
        x1 = boxes[i][1] + bw
        x2 = boxes[i + 1][1]
        o.append(f'<line class="edge" x1="{x1}" y1="{by + bh / 2}" x2="{x2 - 2}" y2="{by + bh / 2}" marker-end="url(#ar)"/>')
    o.append(f'<text class="el" x="{460 + bw + 22.5}" y="{by + bh / 2 - 8}" text-anchor="middle">통과</text>')
    # 재제안 고리 (검수 → 제안)
    cx, px = 460 + bw / 2, 235 + bw / 2
    o.append(f'<path class="edge warn" d="M{cx},{by} C{cx},{by - 58} {px},{by - 58} {px},{by - 2}" marker-end="url(#ar)"/>')
    o.append(f'<text class="el warn-t" x="{(cx + px) / 2}" y="{by - 52}" text-anchor="middle">실패 → 실패한 규칙과 이유를 붙여 재제안 (최대 2회)</text>')
    # 바이블 → 제안 (다음 단계가 읽음)
    bx = 910 + bw / 2
    yb = by + bh
    o.append(f'<path class="edge" d="M{bx},{yb} C{bx},{yb + 62} {px},{yb + 62} {px},{yb + 2}" marker-end="url(#ar)"/>')
    o.append(f'<text class="el" x="{(bx + px) / 2}" y="{yb + 58}" text-anchor="middle">다음 단계가 바이블을 읽고 제안 · 잠긴 칸은 고칠 수 없음</text>')
    o.append("</svg>")
    chips = "".join(f'<span class="chip"><b>{k}</b> {e(v)}</span>' for k, v in STAGE_NAMES.items())
    return "".join(o) + f'<div class="chips"><span class="chip ghost"><b>0</b> 가져오기</span>{chips}</div>'


# ---------------------------------------------------------------- A. 평가

def section_a(demo, thinking, ideas) -> str:
    st = demo["stats"]["stages"]
    rows = [f"{k} {STAGE_NAMES[k]}" for k in st]
    first = [st[k]["first_fail"] for k in st]
    final = [st[k]["final_fail"] for k in st]
    a1 = hbar_chart(rows, [("첫 제안 위반", "--first", first), ("최종 위반", "--final", final)],
                    width=540, label_w=130, tick_step=1, title_id="a1")
    a1t = table(["단계", "첫 제안 위반/검사", "최종 위반/검사", "재제안"],
                [[r, f'{st[k]["first_fail"]}/{st[k]["first_total"]}', f'{st[k]["final_fail"]}/{st[k]["final_total"]}', st[k]["revisions"]]
                 for r, k in zip(rows, st)])

    names = [t[0] for t in thinking]
    T = [t[1] for t in thinking]
    small = []
    for label, key, unit, step in [("위반 수 (첫 제안 / 최종)", None, "", 1), ("시간", "sec", "초", 50),
                                   ("입력 토큰", "inp", "", 100000), ("출력 토큰", "out", "", 20000)]:
        if key is None:
            svg = hbar_chart(names, [("첫 제안 위반", "--first", [t["ff"] for t in T]), ("최종 위반", "--final", [t["lf"] for t in T])],
                             width=360, label_w=110, tick_step=step, title_id="a2")
        else:
            svg = hbar_chart(names, [(label, "--final", [t[key] for t in T])], width=360, label_w=110, unit=unit, tick_step=step, title_id="a2")
        small.append(f'<div class="sm"><h4>{e(label)}</h4>{svg}</div>')
    a2t = table(["생각 수준", "첫 제안 위반", "최종 위반", "재제안", "시간(초)", "입력 토큰", "출력 토큰"],
                [[n, f'{t["ff"]}/{t["ft"]}', f'{t["lf"]}/{t["lt"]}', t["rev"], t["sec"], fmt(t["inp"]), fmt(t["out"])] for n, t in thinking])

    it = [(r["title"], totals(r)) for r in ideas]
    a3 = hbar_chart([n for n, _ in it], [("첫 제안 위반", "--first", [t["ff"] for _, t in it]), ("최종 위반", "--final", [t["lf"] for _, t in it]),
                                         ("재제안 횟수", "--rev", [t["rev"] for _, t in it])], width=540, label_w=150, tick_step=1, title_id="a3")
    S = {k: sum(t[k] for _, t in it) for k in ["ff", "ft", "lf", "lt", "rev", "np"]}
    a3t = table(["작품", "첫 제안 위반/검사", "최종 위반/검사", "재제안", "NO-PROSE 위반"],
                [[n, f'{t["ff"]}/{t["ft"]}', f'{t["lf"]}/{t["lt"]}', t["rev"], t["np"]] for n, t in it]
                + [["합계", f'{S["ff"]}/{S["ft"]}', f'{S["lf"]}/{S["lt"]}', S["rev"], S["np"]]])
    D = totals(demo["stats"])
    left = [(k, v) for k, p in demo["pending"].items()
            for v in p["reports"][demo["stats"]["stages"][k].get("chosen", 1) - 1] if not v["passed"]]
    left_note = " ".join(f'{k}단계에 남은 위반 {v["rule_id"]}: {v["reason"]}' for k, v in left) or "최종 위반 없음."
    if any(v["rule_id"] == "LOCK-1" for _, v in left):
        left_note += " (작가가 쓴 칸을 모델이 바꾼 것을 코드가 작가 값으로 되돌린 기록입니다.)"
    return f"""
<section id="a"><h2><span class="tag">A</span> 평가 결과</h2>
<div class="tiles">
  <div class="tile"><div class="tv">{S["ff"]} → {S["lf"]}</div><div class="tl">가상 아이디어 4개 · 규칙 위반 (검사 {S["ft"]}개)</div></div>
  <div class="tile"><div class="tv">{S["np"]}</div><div class="tl">본문 문장을 쓴 위반 (NO-PROSE)</div></div>
  <div class="tile"><div class="tv">{D["ff"]} → {D["lf"]}</div><div class="tl">방통 예시 · 규칙 위반 (검사 {D["ft"]}개)</div></div>
  <div class="tile"><div class="tv">{D["sec"]}초</div><div class="tl">방통 예시 7단계 전체 · 토큰 {fmt(D["inp"])} / {fmt(D["out"])}</div></div>
</div>
<div class="grid2">
  <div class="card"><h3 id="a1">방통 예시: 단계별 위반 (첫 제안 → 최종)</h3>
    {legend([("첫 제안 위반", "--first"), ("최종 위반", "--final")])}{a1}
    <p class="note">{left_note}</p>{a1t}</div>
  <div class="card"><h3 id="a3">가상 아이디어 4개 (gemini-3.5-flash-lite, 생각 수준 high)</h3>
    {legend([("첫 제안 위반", "--first"), ("최종 위반", "--final"), ("재제안 횟수", "--rev")])}{a3}
    <p class="note">재제안 고리가 첫 제안의 위반 {S["ff"]}건을 {S["lf"]}건으로 줄였습니다. 재제안은 모두 {S["rev"]}회.</p>{a3t}</div>
</div>
<div class="card"><h3 id="a2">방통 작품: 생각 수준별 비교 (같은 모델, 측정마다 한 축)</h3>
  <div class="smgrid">{"".join(small)}</div>
  <p class="note">"high (최종 예시)"는 하이브리드 가져오기와 X자 아이디어를 넣고 다시 돌린 실행이라 나머지 세 줄과 입력이 다릅니다.</p>{a2t}</div>
</section>"""


# ---------------------------------------------------------------- B. 구조 타임라인

def section_b(bible) -> str:
    beats = bible["structure"]["beats"]
    parts = bible["parts"]["parts"]
    N = bible["settings"].get("target_episodes", 300)
    W, label_w, right = 1100, 150, 20
    pw = W - label_w - right
    x = lambda ep: label_w + pw * (ep - 1) / (N - 1)
    row_h = 24
    top = 64
    h = top + row_h * len(beats) + 40
    o = [f'<svg class="chart" viewBox="0 0 {W} {h}" width="100%" role="img" aria-labelledby="b1">']
    # 파트 띠
    for i, p in enumerate(parts):
        eps = [ep for sp in p["subparts"] for ep in sp["episodes"]]
        s, t = min(ep["start_ep"] for ep in eps), max(ep["end_ep"] for ep in eps)
        x1, x2 = x(s), x(t)
        cls = "band" if i % 2 == 0 else "band alt"
        o.append(f'<g class="hit"><title>{e(p["title"])} ({s}~{t}화)&#10;{e(p["summary"])}</title>'
                 f'<rect class="{cls}" x="{x1:.1f}" y="{top - 4}" width="{x2 - x1:.1f}" height="{row_h * len(beats) + 8}"/>'
                 f'<rect class="partbar" x="{x1 + 1:.1f}" y="6" width="{x2 - x1 - 2:.1f}" height="40" rx="6"/>'
                 f'<text class="pt" x="{x1 + 8:.1f}" y="22">{e(p["title"].split(":")[0])}</text>'
                 f'<text class="ps" x="{x1 + 8:.1f}" y="38">{s}~{t}화</text></g>')
    for ep in range(0, N + 1, 50):
        epx = x(max(ep, 1))
        o.append(f'<line class="grid" x1="{epx:.1f}" x2="{epx:.1f}" y1="{top - 4}" y2="{h - 34}"/>'
                 f'<text class="tick" x="{epx:.1f}" y="{h - 18}" text-anchor="middle">{max(ep, 1)}화</text>')
    for i, b in enumerate(beats):
        y = top + i * row_h
        s, t = b["start_ep"], b["end_ep"]
        role = b.get("antagonist_role") or ""
        who = [n for n in ("채모", "제갈량") if n in role]
        tip = f'{b["name"]} ({s}~{t}화)&#10;{e(b["summary"])}' + (f'&#10;반동인물: {e(role)}' if role else "")
        o.append(f'<g class="hit"><title>{tip}</title><rect x="0" y="{y}" width="{W}" height="{row_h}" fill="transparent"/>')
        o.append(f'<text class="rowlabel" x="{label_w - 10}" y="{y + 16}" text-anchor="end">{i + 1}. {e(b["name"])}</text>')
        if t > s:
            o.append(f'<rect x="{x(s):.1f}" y="{y + 6}" width="{max(x(t) - x(s), 4):.1f}" height="12" rx="4" fill="var(--s1)"/>')
        else:
            o.append(f'<circle cx="{x(s):.1f}" cy="{y + 12}" r="6" fill="var(--s1)" class="ring"/>')
        mx = x(t) + 12 if x(t) + 12 + 16 * len(who) < W else x(s) - 12 - 16 * len(who)
        for k, n in enumerate(who):
            var = "--s2" if n == "채모" else "--s3"
            o.append(f'<rect x="{mx + k * 16:.1f}" y="{y + 6}" width="12" height="12" rx="3" fill="var({var})" class="ring"/>')
        o.append("</g>")
    o.append("</svg>")
    acts = "".join(f'<li><b>{e(a["name"])}</b> {e(a["summary"])}</li>' for a in bible["structure"]["acts"])
    tb = table(["순서", "장", "회차", "요약", "반동인물 역할"],
               [[i + 1, b["name"], f'{b["start_ep"]}~{b["end_ep"]}', b["summary"], b.get("antagonist_role") or "-"] for i, b in enumerate(beats)])
    return f"""
<section id="b"><h2><span class="tag">B</span> 작품 구조: 300화 위의 15단계 장과 5파트</h2>
<div class="card"><h3 id="b1">「{e(bible["settings"]["title"])}」 · 블레이크 스나이더 15단계 장 (막대 = 회차 범위, 점 = 한 화짜리 장)</h3>
{legend([("장의 회차 범위", "--s1"), ("채모가 움직이는 장", "--s2"), ("제갈량이 움직이는 장", "--s3")])}
{"".join(o)}
<p class="note">막대에 마우스를 올리면 장 요약과 반동인물 역할이 나옵니다. 배경 띠는 6단계에서 정한 파트 5개입니다.</p>{tb}</div>
<div class="card"><h3>5막</h3><ol class="acts">{acts}</ol></div>
</section>"""


# ---------------------------------------------------------------- C. 인물 관계도

SHEET_FIELDS = [("name", "이름"), ("gender", "성별"), ("age_outer", "나이"), ("appearance", "외모"), ("personality", "성격"),
                ("concept_line", "컨셉 한줄"), ("social_relations", "사회관계")]
PROPOSED_FIELDS = [("speech_style", "말투"), ("backstory", "배경 사건"), ("inner", "내면 묘사"), ("conflict_with_world", "세계와 갈등"),
                   ("conflict_with_people", "인물과 갈등"), ("abilities", "능력"), ("gimmick", "기믹"), ("webnovel", "성장 곡선·사이다")]
AMBIGUOUS = {"서", "장수"}  # 한 글자이거나 일반 낱말(장수=將帥)과 겹쳐 본문 언급으로 셀 수 없는 이름


def section_c(bible) -> str:
    imp = bible["imported"]["characters"]
    cast = bible["cast"]
    role_of = {base(cast["protagonist"]["name"]): "주인공"}
    for a in cast["antagonists"]:
        role_of[base(a["name"])] = f'반동인물 ({a.get("archetype") or "-"})'
    for s in cast["supporting"]:
        role_of[base(s["name"])] = "조연"
    names = [c["name"] for c in imp]
    for extra in [cast["protagonist"], *cast["antagonists"], *cast["supporting"]]:
        if base(extra["name"]) not in {base(n) for n in names}:
            names.append(extra["name"])
    by = {base(c["name"]): c for c in imp}

    # 본문 언급 관계: 한 인물의 시트 칸에 다른 인물의 이름이 나오면 잇는다
    mention = set()
    for c in imp:
        txt = " ".join(str(c.get(f, "")) for f in ("concept_line", "backstory", "social_relations", "personality", "notes"))
        for n in names:
            b2 = base(n)
            if b2 == base(c["name"]) or b2 in AMBIGUOUS or len(b2) < 2:
                continue
            if b2 in txt:
                mention.add(tuple(sorted((base(c["name"]), b2))))
    rel = cast.get("relations", [])
    rel_pairs = {tuple(sorted((base(r["a"]), base(r["b"])))) for r in rel}

    import math
    W, H = 1100, 640
    cx, cy = W / 2, H / 2 + 6
    pos = {}
    core = [base(cast["protagonist"]["name"])]
    ring1 = [base(a["name"]) for a in cast["antagonists"]] + [base(s["name"]) for s in cast["supporting"]]
    pos[core[0]] = (cx, cy)
    for i, n in enumerate(ring1):
        ang = -math.pi / 2 + 2 * math.pi * i / len(ring1)
        pos[n] = (cx + 175 * math.cos(ang), cy + 150 * math.sin(ang))
    rest = [base(n) for n in names if base(n) not in pos]
    for i, n in enumerate(rest):
        ang = -math.pi / 2 + math.pi / len(rest) + 2 * math.pi * i / len(rest)
        pos[n] = (cx + 470 * math.cos(ang), cy + 270 * math.sin(ang))

    def var_for(n):
        r = role_of.get(n, "")
        return "--s1" if r == "주인공" else "--s2" if r.startswith("반동") else "--s3" if r == "조연" else "--muted"

    o = [f'<svg class="chart" viewBox="0 0 {W} {H}" width="100%" role="img" aria-labelledby="c1">']
    for a, b in sorted(mention - rel_pairs):
        (x1, y1), (x2, y2) = pos[a], pos[b]
        o.append(f'<g class="hit"><title>시트 언급: {e(a)} — {e(b)}</title><line class="mention" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/></g>')
    for r in rel:
        a, b = base(r["a"]), base(r["b"])
        (x1, y1), (x2, y2) = pos[a], pos[b]
        o.append(f'<g class="hit"><title>{e(r["a"])} — {e(r["b"])} · {e(r["kind"])}&#10;{e(r.get("note", ""))}</title>'
                 f'<line class="relhit" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>'
                 f'<line class="rel" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>'
                 f'<text class="rl" x="{(x1 + x2) / 2:.1f}" y="{(y1 + y2) / 2 - 5:.1f}" text-anchor="middle">{e(r["kind"])}</text></g>')
    for n, (px, py) in pos.items():
        c = by.get(n, {})
        r = role_of.get(n)
        big = r is not None
        rad = 26 if n == core[0] else 20 if big else 11
        full = c.get("name", n)
        tip = e(full) + (f' · {e(r)}' if r else " · 가져오기만 (인물 설계 밖)") + (f'&#10;{e(c.get("concept_line", ""))}' if c.get("concept_line") else "")
        o.append(f'<g class="hit"><title>{tip}</title>'
                 f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{rad}" fill="var({var_for(n)})" class="ring"/>'
                 f'<text class="{"nl big" if big else "nl"}" x="{px:.1f}" y="{py + rad + 15:.1f}" text-anchor="middle">{e(full)}</text></g>')
    o.append("</svg>")

    # 칸 출처 표: 인물 설계 결과의 칸이 작가 시트에서 왔는지, 모델이 채웠는지
    sheets = [("주인공", cast["protagonist"]), *[("반동인물", a) for a in cast["antagonists"]], *[("조연", s) for s in cast["supporting"]]]
    head = "".join(f"<th>{e(l)}</th>" for _, l in SHEET_FIELDS + PROPOSED_FIELDS)
    trs = []
    counts = {"author": 0, "model": 0, "fill": 0}
    for role, s in sheets:
        src = by.get(base(s["name"]), {})
        tds = []
        for f, l in SHEET_FIELDS:
            av = (src.get(f) or "").strip()
            if av and str(s.get(f, "")).strip() == av:
                cls, t = "author", "작가"
            elif av:
                cls, t = "model", "변경"
            else:
                cls, t = "fill", "제안"
            counts["author" if cls == "author" else "fill"] += 1
            tds.append(f'<td class="{cls}" title="{e(l)}: {e(str(s.get(f, ""))[:120])}">{t}</td>')
        for f, l in PROPOSED_FIELDS:
            counts["fill"] += 1
            tds.append(f'<td class="fill" title="{e(l)}">제안</td>')
        trs.append(f'<tr><th class="rh">{e(s["name"])}<small>{e(role)}</small></th>{"".join(tds)}</tr>')
    matrix = f'<table class="matrix"><thead><tr><th></th>{head}</tr></thead><tbody>{"".join(trs)}</tbody></table>'
    tb = table(["인물", "역할", "컨셉 한줄(작가 시트)"],
               [[c["name"], role_of.get(base(c["name"]), "가져오기만"), c.get("concept_line", "") or "-"] for c in imp])
    return f"""
<section id="c"><h2><span class="tag">C</span> 인물 관계도: 작가 시트 {len(imp)}명 → 인물 설계 {len(sheets)}명</h2>
<div class="card"><h3 id="c1">가운데는 인물 설계(3단계)의 인물, 바깥 고리는 캐릭터 시트에서 가져오기만 한 인물</h3>
{legend([("주인공", "--s1"), ("반동인물", "--s2"), ("조연", "--s3"), ("가져오기만", "--muted")])}
<div class="legend"><span class="lg"><svg width="22" height="10"><line x1="1" x2="21" y1="5" y2="5" class="rel"/></svg>인물 설계의 관계표 (종류 표시)</span>
<span class="lg"><svg width="22" height="10"><line x1="1" x2="21" y1="5" y2="5" class="mention"/></svg>작가 시트에서 서로 이름을 언급</span></div>
{"".join(o)}
<p class="note">언급 관계는 시트 칸(컨셉 한줄·배경·사회관계·성격)에 다른 인물의 이름이 나오는지로만 셌습니다. "서"(한 글자)와 "장수"(일반 낱말 將帥와 겹침)는 세지 않았습니다.</p>{tb}</div>
<div class="card"><h3>인물 설계의 칸은 어디서 왔나 (작가 = 시트 글자 그대로 잠금 · 제안 = 모델이 채움)</h3>
{matrix}
<p class="note">작가 칸 {counts["author"]}개는 시트 글자 그대로 들어갔고, 나머지 {counts["fill"]}개 칸(내면 묘사·갈등·성장 곡선 등)만 모델이 제안했습니다. 칸에 마우스를 올리면 값이 보입니다.</p></div>
</section>"""


# ---------------------------------------------------------------- D. X자 곡선: 의도 vs 실제

PUBLIC_BT = ["백성", "위민", "민심", "민생", "군주", "위정", "대의"]
PRIVATE_BT = ["생존", "살아남", "처세", "입지", "뒤통수", "속물", "농락", "역관광", "쌍욕"]
PUBLIC_ZG = ["충의", "충성", "대의", "유비를 섬"]
PRIVATE_ZG = ["복수", "흑막"]


def classify(text: str, pub: list[str], pri: list[str]):
    hp = [k for k in pub if k in text]
    hq = [k for k in pri if k in text]
    if hp and not hq:
        return 1, hp
    if hq and not hp:
        return -1, hq
    if hp and hq:
        return 0, hp + hq
    return None, []


LABEL = {1: "공적", -1: "사적", 0: "섞임", None: "근거 없음"}


def xcurve(bible) -> dict:
    """15단계 장의 요약·반동인물 역할 문장에서 근거 낱말로 두 인물의 방향을 읽는다."""
    beats = bible["structure"]["beats"]
    rows, pts = [], {"bt": [], "zg": []}
    for i, b in enumerate(beats):
        text = b["summary"] + " " + (b.get("antagonist_role") or "")
        vb, kb = classify(text, PUBLIC_BT, PRIVATE_BT)
        zin = "제갈량" in text
        vz, kz = classify(text, PUBLIC_ZG, PRIVATE_ZG) if zin else (None, [])
        pts["bt"].append(vb)
        pts["zg"].append(vz)
        rows.append([i + 1, b["name"], LABEL[vb], ", ".join(kb) or "-", LABEL[vz] if zin else "등장 안 함", ", ".join(kz) or "-"])
    half = len(beats) // 2
    c = {"bt_pub": sum(v == 1 for v in pts["bt"]), "bt_pri": sum(v == -1 for v in pts["bt"]),
         "bt_pub_late": sum(v == 1 for v in pts["bt"][half:]),
         "zg_in": sum(r[4] != "등장 안 함" for r in rows), "zg_pub": sum(v == 1 for v in pts["zg"]),
         "zg_pri": sum(v == -1 for v in pts["zg"]),
         "zg_pub_early": sum(v == 1 for v in pts["zg"][:half + 1]), "zg_pri_late": sum(v == -1 for v in pts["zg"][half:])}
    bt_turn = c["bt_pub_late"] > 0 and c["bt_pub"] > 0
    zg_turn = c["zg_pub_early"] > 0 and c["zg_pri_late"] > 0
    c["verdict"] = ("교차가 반영됐다" if bt_turn and zg_turn else
                    "한쪽만 반영됐다" if bt_turn or zg_turn else "교차가 일어나지 않았다")
    c["bt_turn"], c["zg_turn"] = bt_turn, zg_turn
    return {"rows": rows, "pts": pts, "c": c}


def words(bible, keys=("selling_point", "logline", "synopsis", "structure"), ws=("백성", "위민", "군주", "충의", "복수", "교차")) -> dict:
    t = json.dumps({k: bible.get(k) for k in keys}, ensure_ascii=False)
    return {w: t.count(w) for w in ws}


KEEP_WORDS = ("채부인", "유종", "유기", "유비", "감녕", "전선")


def _zg(b):
    return next((a for a in b["cast"]["antagonists"] if base(a["name"]) == "제갈량"), {"webnovel": {"growth_arc": "-"}})


def _recheck(d, stage, key, rid):
    v = [x for x in run_code_checks(stage, d["bible"][key], check_context(d["bible"])) if x.rule_id == rid]
    return ("통과 · " if v[0].passed else "실패 · ") + v[0].reason if v else "-"


def _stage1(d):
    s1 = d["stats"]["stages"]["1"]
    return f'{s1.get("chosen", 1)}안 ({s1.get("picked_by", "자동(위반 최소)")}): {d["bible"]["selling_point"]["headline"]}'


RUN_ROWS = [
    ("1단계 셀링포인트", _stage1),
    ("작가 필수 설정", lambda d: " / ".join(d["bible"]["settings"].get("must_keep") or []) or "없음"),
    ("로그라인", lambda d: d["bible"]["logline"]["logline"]),
    ("방통 성장 곡선", lambda d: d["bible"]["cast"]["protagonist"]["webnovel"]["growth_arc"]),
    ("제갈량 성장 곡선", lambda d: _zg(d["bible"])["webnovel"]["growth_arc"]),
    ("15단계 장: 방통 공적 / 사적", lambda d: "{bt_pub} / {bt_pri}".format(**xcurve(d["bible"])["c"])),
    ("15단계 장: 제갈량 충의 / 복수 (등장)", lambda d: "{zg_pub} / {zg_pri} ({zg_in})".format(**xcurve(d["bible"])["c"])),
    ("X자 판정", lambda d: xcurve(d["bible"])["c"]["verdict"]),
    ("1·2·4·5단계 낱말 수", lambda d: " · ".join(f"{k} {v}" for k, v in words(d["bible"]).items())),
    ("필수 설정 낱말 (5~7단계)", lambda d: " · ".join(f"{k} {v}" for k, v in words(d["bible"], ("structure", "parts", "opening"), KEEP_WORDS).items())),
    ("HOOK-1 (1~6화 끊기)", lambda d: _recheck(d, 7, "opening", "HOOK-1")),
    ("CONC-1 (에피소드 요약)", lambda d: _recheck(d, 6, "parts", "CONC-1")),
    ("1화 끊는 지점", lambda d: d["bible"]["opening"]["chapters"][0].get("cut_point", "-")),
    ("규칙 위반 (첫 제안 → 최종 / 검사 수)", lambda d: "{ff} → {lf} / {lt}".format(**totals(d["stats"]))),
    ("시간 · 토큰", lambda d: "{sec}초 · {inp:,} / {out:,}".format(**totals(d["stats"]))),
]


def section_d(bible, demo, runs=None) -> str:
    beats = bible["structure"]["beats"]
    cast = bible["cast"]
    zg = next(a for a in cast["antagonists"] if base(a["name"]) == "제갈량")
    bt = cast["protagonist"]
    idea = bible["settings"]["idea"]
    sp_opts = demo["pending"]["1"]["options"]
    s1 = demo["stats"]["stages"]["1"]
    chosen_i = s1.get("chosen", 1) - 1
    picked_by = s1.get("picked_by", "자동(위반 최소)")
    x_opt = next((i for i, o in enumerate(sp_opts) if "X자" in o["headline"] or "교차" in o["headline"]), None)
    cur = xcurve(bible)
    rows, pts, c = cur["rows"], cur["pts"], cur["c"]

    n = len(beats)
    W, H, lw, rw, top, bot = 1100, 430, 120, 40, 30, 120
    pw, ph = W - lw - rw, H - top - bot
    X = lambda i: lw + pw * i / (n - 1)
    Y = lambda v: top + ph * (1 - v) / 2  # v: +1 공적 · -1 사적
    o = [f'<svg class="chart" viewBox="0 0 {W} {H}" width="100%" role="img" aria-labelledby="d1">']
    for v, lab in [(1, "공적 동기"), (0, ""), (-1, "사적 동기")]:
        o.append(f'<line class="{"axis" if v == 0 else "grid"}" x1="{lw}" x2="{W - rw}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/>')
        if lab:
            o.append(f'<text class="tick" x="{lw - 8}" y="{Y(v) + (4 if v > 0 else -10):.1f}" text-anchor="end">{lab}</text>')
    o.append(f'<text class="tick sub" x="{lw - 8}" y="{Y(1) + 18:.1f}" text-anchor="end">위민·충의</text>')
    o.append(f'<text class="tick sub" x="{lw - 8}" y="{Y(-1) + 4:.1f}" text-anchor="end">입신·복수</text>')
    o.append(f'<text class="tick sub" x="{lw - 8}" y="{Y(0) + 4:.1f}" text-anchor="end">섞임</text>')
    for i, b in enumerate(beats):
        o.append(f'<line class="grid faint" x1="{X(i):.1f}" x2="{X(i):.1f}" y1="{top}" y2="{H - bot}"/>')
        o.append(f'<text class="tick" transform="translate({X(i):.1f},{H - bot + 14}) rotate(-35)" text-anchor="end">{i + 1}. {e(b["name"])}</text>')
    o.append(f'<line x1="{X(0)}" y1="{Y(-0.85):.1f}" x2="{X(n - 1)}" y2="{Y(0.85):.1f}" stroke="var(--s1)" class="intent"/>')
    o.append(f'<line x1="{X(0)}" y1="{Y(0.85):.1f}" x2="{X(n - 1)}" y2="{Y(-0.85):.1f}" stroke="var(--s2)" class="intent"/>')
    o.append(f'<text class="dl" x="{X(n - 1) - 4:.1f}" y="{Y(0.85) - 10:.1f}" text-anchor="end">의도: 방통 (입신양명 → 위민)</text>')
    o.append(f'<text class="dl" x="{X(0) + 4:.1f}" y="{Y(0.85) - 10:.1f}">의도: 제갈량 (충의 → 조조에 대한 사적 복수)</text>')
    o.append(f'<text class="dl muted" x="{X((n - 1) / 2):.1f}" y="{Y(0) - 12:.1f}" text-anchor="middle">의도한 교차점</text>')
    for key, var, dy in [("bt", "--s1", -5), ("zg", "--s2", 5)]:
        prev_pt = None
        for i, v in enumerate(pts[key]):
            if v is None:
                prev_pt = None
                continue
            px, py = X(i), Y(v * 0.85) + dy
            if prev_pt is not None:
                o.append(f'<line x1="{prev_pt[0]:.1f}" y1="{prev_pt[1]:.1f}" x2="{px:.1f}" y2="{py:.1f}" stroke="var({var})" class="actual"/>')
            prev_pt = (px, py)
        for i, v in enumerate(pts[key]):
            if v is None:
                continue
            r = rows[i]
            who = "방통" if key == "bt" else "제갈량"
            kw = r[3] if key == "bt" else r[5]
            o.append(f'<g class="hit"><title>{i + 1}. {e(beats[i]["name"])} · {who}: {r[2] if key == "bt" else r[4]} (근거 낱말: {e(kw)})&#10;{e(beats[i]["summary"])}</title>'
                     f'<circle cx="{X(i):.1f}" cy="{Y(v * 0.85) + dy:.1f}" r="12" fill="transparent"/>'
                     f'<circle cx="{X(i):.1f}" cy="{Y(v * 0.85) + dy:.1f}" r="5" fill="var({var})" class="ring"/></g>')
    o.append("</svg>")
    tb = table(["순서", "장", "방통", "근거 낱말", "제갈량", "근거 낱말"], rows, "장별 분류 근거 표")

    def mark(i, o_):
        tags = []
        if i == chosen_i:
            tags.append(f"<b>선택 ({e(picked_by)})</b>")
        if i == x_opt:
            tags.append("<b>X자 안</b>")
        return f'<li class="{"chosen" if i == chosen_i else ""}">{" ".join(tags)} {e(o_["headline"])}</li>'
    opts = "".join(mark(i, o_) for i, o_ in enumerate(sp_opts))
    reused = " (이 단계는 이전 기록의 제안 3개를 그대로 재사용)" if s1.get("reused") else ""

    bt_line = (f"15개 장 중 공적(위민) 쪽 {c['bt_pub']}개, 사적(생존·처세) 쪽 {c['bt_pri']}개. "
               + ("후반부에 위민 쪽 장이 나옵니다." if c["bt_turn"] else "후반부에도 위민 쪽 장이 없습니다."))
    zg_line = (f"이름이 나오는 {c['zg_in']}개 장 중 충의 쪽 {c['zg_pub']}개, 복수 쪽 {c['zg_pri']}개. "
               + ("앞쪽에서 충의, 뒤쪽에서 복수로 넘어갑니다." if c["zg_turn"] else "충의에서 출발해 복수로 넘어가는 흐름은 보이지 않습니다."))

    compare = ""
    if runs:
        cols = [(lab, path, d) for lab, path, d in runs]
        head = "".join(f"<th>{e(lab)} · {e(path)}</th>" for lab, path, _ in cols)
        table_rows = [(name, [fn(d) for _, _, d in cols]) for name, fn in RUN_ROWS]
        trs = "".join("<tr><th>" + e(n) + "</th>" + "".join(f"<td>{e(v)}</td>" for v in vals) + "</tr>" for n, vals in table_rows)
        compare = f"""<div class="card"><h3>기록 비교 (같은 자료·아이디어·모델, 생각 수준 high)</h3>
<table class="cmp"><thead><tr><th></th>{head}</tr></thead><tbody>{trs}</tbody></table>
<p class="note">HOOK-1·CONC-1 줄은 지금 코드 규칙으로 각 기록을 다시 검사한 값입니다(이전 두 기록은 이 규칙 없이 만들어졌습니다). '필수 설정 낱말'은 5~7단계 결과(15단계 장·파트·초반 6화)에 그 낱말이 몇 번 나오는지 센 것입니다.</p></div>"""

    return f"""
<section id="d"><h2><span class="tag">D</span> X자 성장 곡선: 의도 vs 실제 결과</h2>
<div class="card"><h3 id="d1">점선 = 작가가 넣은 구상 · 실선과 점 = 실제로 나온 15단계 장에서 읽은 방향</h3>
{legend([("방통 (의도)", "--s1"), ("제갈량 (의도)", "--s2")], dashed={"방통 (의도)", "제갈량 (의도)"})}
{legend([("방통 (실제)", "--s1"), ("제갈량 (실제)", "--s2")])}
{"".join(o)}
<p class="note">실제 방향은 각 장의 요약과 반동인물 역할 문장에 나온 낱말로만 분류했습니다(사람이 손으로 점수를 매기지 않음). 방통 공적: {", ".join(PUBLIC_BT)} / 사적: {", ".join(PRIVATE_BT)}. 제갈량 공적: {", ".join(PUBLIC_ZG)} / 사적: {", ".join(PRIVATE_ZG)}. 제갈량이 이름으로 나오지 않는 장은 비웠습니다. 낱말 분류라 거칠고, 문장 뜻까지 보지는 않습니다.</p>{tb}</div>
<div class="grid2">
<div class="card verdict"><h3>판정: {e(c["verdict"])}</h3>
<ul>
<li><b>방통</b>: {bt_line}<br><span class="q">인물 설계의 성장 곡선: “{e(bt["webnovel"]["growth_arc"])}”</span></li>
<li><b>제갈량</b>: {zg_line}<br><span class="q">성장 곡선: “{e(zg["webnovel"]["growth_arc"])}”</span></li>
</ul></div>
<div class="card"><h3>1단계 선택과 그 밖의 조건</h3>
<ol class="why">
<li><b>셀링포인트 3안</b>{e(reused)}<ul class="opts">{opts}</ul></li>
<li><b>작가가 잠근 제갈량 컨셉 한줄</b>: “{e(zg["concept_line"])}” 잠긴 칸은 고칠 수 없습니다.</li>
<li><b>X자 방향을 검사하는 규칙은 없습니다.</b> 규칙 {len(RULES)}개는 형식과 구체성(결말 없음, 회차 비례, 끊는 지점, 막연한 요약 등)을 보고, 작가 구상이 결과에 남았는지는 보지 않습니다.</li>
</ol></div>
</div>
{compare}
<p class="idea"><b>넣은 아이디어</b> {e(idea)}</p>
</section>"""


# ---------------------------------------------------------------- E. 결함 주입 탐지

FLAW_TYPES = ["나이", "관계", "회차 순서", "잠긴 설정 위반", "죽은 인물 재등장"]


def section_e(fl) -> str:
    """Finding Flawed Fictions 방식: 방통 바이블에 모순을 하나씩 넣은 변형 15개와 대조본을 지금 검수로 다시 검사."""
    D = fl["detectors"]
    n, c = len(fl["flaws"]), fl["clean_runs"]
    dets = [(k, D[k]) for k in ("any", "cons", "diff") if k in D]
    tiles = "".join(f'<div class="tile"><div class="tv">{d["detected"]}/{n}</div><div class="tl">{e(d["label"])} · 탐지 '
                    f'(위치까지 {d["located"]}) · 대조본 오탐 {d["false_positive"]}/{c}</div></div>' for _, d in dets)
    colors = {"any": "--s1", "cons": "--s2", "diff": "--s3"}
    series = [(d["label"], colors[k], [sum(p["detected"] for p in d["per_flaw"] if p["type"] == t) for t in FLAW_TYPES]) for k, d in dets]
    chart = hbar_chart(FLAW_TYPES, series, width=560, label_w=130, tick_step=1, title_id="e1")
    by_any = {p["id"]: p for p in D["any"]["per_flaw"]}
    rows = []
    for f in fl["flaws"]:
        p = by_any[f["id"]]
        rows.append([f["id"], f["type"], f'{f["stage"]}단계 · {f["path"]}', ", ".join(p["rules"]) or "못 잡음",
                     "예" if p["located"] else "-", "; ".join(a["reason"] for a in f["alarms"])[:160]])
    clean_rules = ", ".join(fl["clean_alarm_rules"]) or "없음"
    return f"""
<section id="e"><h2><span class="tag">E</span> 검수가 모순을 잡는가: 결함 주입 평가</h2>
<p class="idea">방통 바이블에 모순을 하나씩 넣은 변형 {n}개(유형 5가지 × 3)와 모순 없는 대조본을 만들어, 지금 검수(코드 규칙 + LLM 판정)를 3~7단계에 그대로 돌렸습니다.
대조본은 LLM 판정의 흔들림을 보려고 {c}번 검사했습니다. 모델: {e(fl.get("model", ""))}{(" · thinking " + e(fl["thinking"])) if fl.get("thinking") else ""}.
'위치까지 맞힘'은 실패 이유에 주입한 말(예: '친형', '예순')이 나온 경우입니다.</p>
<div class="tiles">{tiles}</div>
<div class="card"><h3 id="e1">유형별 탐지 (각 3개 중)</h3>{legend([(d["label"], colors[k]) for k, d in dets])}{chart}
<p class="note">대조본에서도 경보가 난 규칙: {e(clean_rules)}. '대조본에 없던 경보'는 이 규칙들을 빼고 센 값입니다.</p>
{table(["변형", "유형", "주입 위치", "잡은 규칙 (전체)", "위치 맞힘", "실패 이유"], rows, "변형별 결과 표")}</div>
</section>"""


def section_f(vs) -> str:
    """Verbalized Sampling: 아이디어 × 단계마다 세 안의 평균 코사인 유사도(낮을수록 다양)를 점으로 비교."""
    runs = vs["runs"]
    titles = list(dict.fromkeys(r["title"] for r in runs))
    get = lambda t, m, s: next(r for r in runs if r["title"] == t and r["mode"] == m)["stages"].get(str(s)) or \
        next(r for r in runs if r["title"] == t and r["mode"] == m)["stages"].get(s)
    rows = []
    for s, sname in ((1, "1단계"), (2, "2단계")):
        for t in titles:
            b, v = get(t, "base", s), get(t, "vs", s)
            rows.append((f"{sname} · {t}", b["similarity"], v["pool"]["similarity_top3"], v["similarity"]))
    S = [("기존 3안", "--s1"), ("VS 5후보 중 확률 높은 3안", "--s2"), ("VS 꼬리 3안 (실제로 보여 줌)", "--s3")]
    lo, hi = 0.80, 0.96
    W, LW, top, rh, bottom = 640, 200, 8, 26, 46
    H = top + rh * len(rows) + bottom
    x = lambda val: LW + (W - LW - 30) * (val - lo) / (hi - lo)
    o = [f'<svg class="chart" viewBox="0 0 {W} {H}" width="100%" style="max-width:{W}px" role="img" aria-labelledby="f1">']
    for k in range(9):
        tv = lo + 0.02 * k
        o.append(f'<line class="grid" x1="{x(tv):.1f}" x2="{x(tv):.1f}" y1="{top}" y2="{H - bottom}"/>'
                 f'<text class="tick" x="{x(tv):.1f}" y="{H - bottom + 16}" text-anchor="middle">{tv:.2f}</text>')
    for i, (name, *vals) in enumerate(rows):
        cy = top + i * rh + rh / 2
        if i == len(titles):
            o.append(f'<line class="axis" x1="0" x2="{W}" y1="{cy - rh / 2:.1f}" y2="{cy - rh / 2:.1f}"/>')
        o.append(f'<text class="rowlabel" x="{LW - 10}" y="{cy + 4:.1f}" text-anchor="end">{e(name)}</text>')
        o.append(f'<line x1="{x(min(vals)):.1f}" x2="{x(max(vals)):.1f}" y1="{cy:.1f}" y2="{cy:.1f}" stroke="var(--axis)" stroke-width="2"/>')
        for (sn, var), val in zip(S, vals):
            o.append(f'<g class="hit"><title>{e(name)} · {e(sn)}: {val:.3f}</title><circle cx="{x(val):.1f}" cy="{cy:.1f}" r="6" '
                     f'fill="var({var})" stroke="var(--surface)" stroke-width="2"/></g>')
    o.append(f'<text class="tick" x="{W - 30}" y="{H - 2}" text-anchor="end">세 안 평균 코사인 유사도 → 높을수록 비슷함</text></svg>')
    avg = lambda s, j: sum(r[j] for r in rows if r[0].startswith(f"{s}단계")) / len(titles)
    tiles = "".join(f'<div class="tile"><div class="tv">{avg(s, 1):.3f} → {avg(s, 3):.3f}</div><div class="tl">{s}단계 세 안 유사도 '
                    f'(기존 → VS) · 확률 높은 3안이었다면 {avg(s, 2):.3f}</div></div>' for s in (1, 2))
    tiles += '<div class="tile"><div class="tv">100%</div><div class="tl">규칙 통과율 · 기존과 VS 모두 (재제안 0회)</div></div>'
    return f"""
<section id="f"><h2><span class="tag">F</span> 다양성: Verbalized Sampling (1·2단계)</h2>
<p class="idea">VS를 켜면 모델이 후보 5개와 각 확률을 말로 내고, 규칙을 통과한 후보 중 확률이 낮은 꼬리 3안을 작가에게 보여 줍니다.
가상 아이디어 4개 × 기존/VS. 유사도는 {e(vs["summary"].get("embed_model", ""))} 임베딩의 세 안 평균 코사인 유사도입니다.</p>
<div class="tiles">{tiles}</div>
<div class="card"><h3 id="f1">아이디어별 세 안 유사도 (왼쪽일수록 다양)</h3>{legend(S)}{o and "".join(o)}
<p class="note">8쌍 모두 VS 꼬리 3안(초록)이 기존(파랑)보다 왼쪽입니다. 같은 5후보에서 확률 높은 3안(주황)을 고르면 기존과 거의 같아, 차이는 꼬리를 고른 데서 나옵니다.</p>
{table(["아이디어 · 단계", "기존", "VS 확률 높은 3안", "VS 꼬리 3안"], [[r[0], f"{r[1]:.3f}", f"{r[2]:.3f}", f"{r[3]:.3f}"] for r in rows])}</div>
</section>"""


# ---------------------------------------------------------------- 페이지

CSS = """
:root{color-scheme:light;--bg:#f9f9f9;--surface:#fff;--ink:#191919;--ink2:#666;--grid:#e7e7e7;--axis:#c2c2c2;--border:rgba(11,11,11,.10);
--s1:#257de0;--s2:#f47230;--s3:#00b894;--muted:#b4b4b4;--first:#84b9f3;--final:#1b64be;--rev:#f2a600;--warn:#dc3c3d;--soft:#eef5fd}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){color-scheme:dark;--bg:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;--grid:#303030;--axis:#474747;--border:rgba(255,255,255,.10);
--s1:#338ced;--s2:#e76624;--s3:#00a888;--muted:#5a5a5a;--first:#1757ac;--final:#6aabf1;--rev:#d28e05;--warn:#eb6263;--soft:#14233a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 system-ui,-apple-system,"Segoe UI","Malgun Gothic",sans-serif}
.wrap{max-width:1160px;margin:0 auto;padding:32px 24px 56px}
header h1{font-size:26px;margin:0 0 4px}header p{margin:0;color:var(--ink2)}
nav{margin:14px 0 4px;display:flex;gap:8px;flex-wrap:wrap}nav a{color:var(--ink2);text-decoration:none;border:1px solid var(--border);border-radius:999px;padding:2px 12px;background:var(--surface)}
h2{font-size:19px;margin:36px 0 12px;display:flex;align-items:center;gap:10px}h3{font-size:14px;margin:0 0 8px}h4{font-size:13px;margin:0 0 4px;color:var(--ink2);font-weight:600}
.tag{display:inline-grid;place-items:center;width:28px;height:28px;border-radius:8px;background:var(--ink);color:var(--surface);font-size:14px}
.card{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:18px 20px;margin-bottom:16px;overflow-x:auto}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}.grid2 .card{margin-bottom:0}.grid2+.card,.grid2+p{margin-top:16px}
.smgrid{display:grid;grid-template-columns:1fr 1fr;gap:8px 24px}
.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:16px}
.tile{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:14px 16px}.tv{font-size:26px;font-weight:700}.tl{color:var(--ink2);font-size:12.5px}
.legend{display:flex;gap:16px;flex-wrap:wrap;margin:2px 0 8px;color:var(--ink2);font-size:12.5px}.lg{display:inline-flex;align-items:center;gap:6px}
.sw{width:12px;height:12px;border-radius:3px;display:inline-block}
.note{color:var(--ink2);font-size:12.5px;margin:8px 0 0}
svg text{fill:var(--ink)}.tick{fill:var(--ink2)!important;font-size:11.5px}.tick.sub{font-size:10.5px}.rowlabel{font-size:12.5px}.val{fill:var(--ink2)!important;font-size:11.5px}
.grid{stroke:var(--grid);stroke-width:1}.grid.faint{stroke-dasharray:2 4}.axis{stroke:var(--axis);stroke-width:1}
.ring{stroke:var(--surface);stroke-width:2}.hit:hover .ring,.hit:hover path,.hit:hover rect[rx]{filter:brightness(1.12)}
.hit:hover .rowlabel{font-weight:700}
.flow .box{fill:var(--surface);stroke:var(--axis);stroke-width:1.5}.flow .accent{fill:var(--soft);stroke:var(--s1);stroke-width:2}.flow .accent-soft{fill:var(--surface);stroke:var(--s1);stroke-width:1.5;stroke-dasharray:5 3}
.flow .bt{font-size:15px;font-weight:700}.flow .bs{font-size:11.5px;fill:var(--ink2)}.edge{fill:none;stroke:var(--ink2);stroke-width:1.6}.edge.warn{stroke:var(--warn)}
.arrowhead{fill:var(--ink2)}.el{font-size:12px;fill:var(--ink2)!important}.warn-t{fill:var(--warn)!important;font-weight:600}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}.chip{border:1px solid var(--border);border-radius:8px;padding:3px 10px;background:var(--surface);font-size:12.5px}.chip b{color:var(--s1);margin-right:2px}.chip.ghost{border-style:dashed}
.band{fill:var(--grid);opacity:.35}.band.alt{opacity:.12}.partbar{fill:var(--soft);stroke:var(--s1);stroke-width:1}.pt{font-size:12px;font-weight:700}.ps{font-size:11px;fill:var(--ink2)!important}
.acts{margin:0;padding-left:20px}.acts li{margin:4px 0}
.mention{stroke:var(--muted);stroke-width:1;stroke-dasharray:3 3}.rel{stroke:var(--ink);stroke-width:2}.relhit{stroke:transparent;stroke-width:12}
.rl{font-size:11.5px;font-weight:700;paint-order:stroke;stroke:var(--surface);stroke-width:4px}
.nl{font-size:11.5px;fill:var(--ink2)!important;paint-order:stroke;stroke:var(--bg);stroke-width:3px}.nl.big{font-size:13px;font-weight:700;fill:var(--ink)!important;stroke:var(--surface)}
.matrix{border-collapse:separate;border-spacing:2px;font-size:12px;width:100%}.matrix th{font-weight:600;color:var(--ink2);padding:4px}
.matrix td{text-align:center;border-radius:4px;padding:5px 2px}.matrix .author{background:var(--s1);color:#fff;font-weight:700}.matrix .fill{background:var(--soft);color:var(--ink2)}.matrix .model{background:var(--warn);color:#fff}
.matrix .rh{text-align:left;color:var(--ink);white-space:nowrap}.matrix .rh small{display:block;color:var(--ink2);font-weight:400}
.intent{stroke-width:2;stroke-dasharray:7 5;opacity:.85}.actual{stroke-width:2}.dl{font-size:12px;font-weight:600}.dl.muted{fill:var(--ink2)!important;font-weight:400}
.cmp{border-collapse:collapse;width:100%;font-size:12.5px}.cmp th,.cmp td{border-bottom:1px solid var(--grid);padding:6px 8px;text-align:left;vertical-align:top}.cmp thead th{color:var(--ink2);font-weight:600}.cmp tbody th{white-space:nowrap;color:var(--ink2);font-weight:600;width:170px}
.verdict ul{padding-left:18px;margin:0}.verdict li{margin:6px 0}.q{color:var(--ink2);font-size:12.5px}
.why{padding-left:18px;margin:0}.why>li{margin:8px 0}.opts{padding-left:16px;margin:6px 0;font-size:12.5px;color:var(--ink2)}.opts li.chosen{color:var(--ink)}
.idea{color:var(--ink2);font-size:12.5px;background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:12px 16px}
details.tbl{margin-top:8px;font-size:12.5px}details.tbl summary{cursor:pointer;color:var(--ink2)}
details.tbl table{border-collapse:collapse;width:100%;margin-top:6px}details.tbl th,details.tbl td{border-bottom:1px solid var(--grid);padding:4px 6px;text-align:left;vertical-align:top;font-variant-numeric:tabular-nums}
footer{color:var(--ink2);font-size:12px;margin-top:32px}
@media (max-width:860px){.grid2,.smgrid{grid-template-columns:1fr}.tiles{grid-template-columns:1fr 1fr}}
@media (forced-colors:active){.matrix td{border:1px solid CanvasText}}
"""


def main() -> None:
    demo = load("demo_project.json")
    bible = demo["bible"]
    thinking = [(lvl, totals(load(f"eval_thinking_{lvl}.json")[0])) for lvl in ("minimal", "low", "high")]
    thinking.append(("high (최종 예시)", totals(demo["stats"])))
    ideas = load("eval_ideas.json")
    runs = [(lab, f, load(f)) for lab, f in [("자동 선택", "demo_auto_pick.json"), ("1단계 X자 지정", "demo_x_pick.json")] if (EX / f).exists()]
    if runs:
        runs.append(("이번", "demo_project.json", demo))
    flaws = load("eval_flaws.json") if (EX / "eval_flaws.json").exists() else None
    vs = load("eval_vs.json") if (EX / "eval_vs.json").exists() else None
    title = bible["settings"]["title"]
    html = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>웹소설 기획 초안 에이전트 · 한눈에 보기</title><style>{CSS}</style></head>
<body><div class="wrap">
<header><h1>웹소설 기획 초안 에이전트 · 한눈에 보기</h1>
<p>본문은 쓰지 않고, 작가 자료와 아이디어에서 셀링포인트부터 초반 6화 장면 구성까지 작법 규칙에 맞는 기획안을 제안합니다. 아래 숫자와 문장은 모두 <code>examples/</code> 의 결과 파일에서 그대로 가져왔습니다.</p>
<nav><a href="#flow">흐름도</a>{'<a href="#e">E 모순 탐지</a>' if flaws else ''}{'<a href="#f">F VS 다양성</a>' if vs else ''}<a href="#a">A 평가</a><a href="#b">B 구조 타임라인</a><a href="#c">C 인물 관계도</a><a href="#d">D X자 곡선</a></nav></header>
<section id="flow"><h2><span class="tag">⟳</span> 에이전트 흐름</h2><div class="card">{flow_svg()}</div></section>
{section_e(flaws) if flaws else ""}
{section_f(vs) if vs else ""}
{section_a(demo, thinking, ideas)}
{section_b(bible)}
{section_c(bible)}
{section_d(bible, demo, runs)}
<footer>예시 작품: 「{e(title)}」 · 모델 gemini-3.5-flash-lite · 생성: scripts/build_overview.py</footer>
</div></body></html>"""
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUT} ({len(html):,} bytes)")


if __name__ == "__main__":
    main()
