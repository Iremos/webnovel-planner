"""Verbalized Sampling(arXiv 2510.01171) 평가: 가상 아이디어 4개 × (기존 / VS) 로 1·2단계를 돌려
세 안끼리의 임베딩 코사인 유사도(낮을수록 다양)와 규칙 통과율을 비교한다.

    PLANNER_PROVIDER=gemini PLANNER_GEMINI_THINKING=high python scripts/eval_vs.py

결과: examples/eval_vs.json (안·확률·검수 결과·유사도 전부) 와 README 용 표(표준 출력).
임베딩은 같은 Gemini 키로 Gemini 임베딩 모델을 쓴다 (PLANNER_EMBED_MODEL, 기본 gemini-embedding-001).
"""
from __future__ import annotations

import itertools
import json
import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from planner import llm  # noqa: E402
from planner.agent import propose, summarize_for_memory  # noqa: E402
from planner.bible import Store  # noqa: E402
from planner.schemas import STAGES  # noqa: E402
from run_pipeline import best_option  # noqa: E402

EMBED_MODEL = os.environ.get("PLANNER_EMBED_MODEL", "gemini-embedding-001")


def option_text(stage: int, o: dict) -> str:
    """유사도를 볼 내용: 근거(why)·확률(prob)처럼 방향과 무관한 칸은 뺀다."""
    if stage == 1:
        return " / ".join([o["headline"], o["core_fantasy"], o["differentiator"], ", ".join(o.get("tropes", []))])
    return " / ".join([o["logline"], o["full_plot"]])


def embed(texts: list[str]) -> list[list[float]]:
    from google import genai
    from google.genai import types
    c = genai.Client()
    for attempt in range(6):
        try:
            r = c.models.embed_content(model=EMBED_MODEL, contents=texts,
                                       config=types.EmbedContentConfig(task_type="SEMANTIC_SIMILARITY"))
            return [e.values for e in r.embeddings]
        except Exception:  # 429(분당 한도) 등: 기다렸다가 다시
            if attempt == 5:
                raise
            time.sleep(30 + 10 * attempt)
    return []


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def mean_pairwise(vecs: list[list[float]]) -> float:
    pairs = list(itertools.combinations(range(len(vecs)), 2))
    return sum(cosine(vecs[i], vecs[j]) for i, j in pairs) / len(pairs)


def pass_stats(reports: list[list[dict]]) -> dict:
    vs = [v for rep in reports for v in rep]
    return {"checks": len(vs), "passed": sum(v["passed"] for v in vs),
            "options_clean": sum(all(v["passed"] or v["severity"] != "fail" for v in rep) for rep in reports),
            "options": len(reports)}


def run_one(n: int, idea: dict, mode: str) -> dict:
    db = ROOT / "data" / f"eval_vs_{mode}_{n}.db"  # 스레드마다 따로 (SQLite 잠금 피하기)
    if db.exists():
        db.unlink()
    store = Store(db)
    pid = store.create(idea)
    out = {"title": idea["title"], "mode": mode, "stages": {}}
    t0 = time.time()
    for stage in (1, 2):
        b = store.load(pid)
        prop = propose(b, stage, vs=(mode == "vs"))
        i = best_option(prop["reports"])
        store.commit_stage(pid, STAGES[stage]["key"], prop["options"][i], summarize_for_memory(stage, prop, i),
                           prop["reports"][i], f"평가: {stage}단계 {i + 1}안")
        vecs = embed([option_text(stage, o) for o in prop["options"]])
        rec = {"options": prop["options"], "reports": prop["reports"], "revisions": prop["revisions"],
               "similarity": round(mean_pairwise(vecs), 4), "final": pass_stats(prop["reports"]),
               "first": pass_stats(prop["first_reports"]), "chosen": i}
        if prop.get("vs_pool"):
            pool = prop["vs_pool"]
            pvecs = embed([option_text(stage, o) for o in pool["options"]])
            rec["pool"] = {"probs": [o.get("prob") for o in pool["options"]], "chosen": pool["chosen"],
                           "similarity_all5": round(mean_pairwise(pvecs), 4),
                           "pass": pass_stats(pool["reports"])}
            # 같은 5개 안에서 확률이 높은 3안을 골랐다면의 유사도 (꼬리 고르기의 효과)
            top = sorted(range(len(pool["options"])), key=lambda k: -(pool["options"][k].get("prob") or 0))[:3]
            rec["pool"]["similarity_top3"] = round(mean_pairwise([pvecs[k] for k in top]), 4)
        out["stages"][stage] = rec
        print(f"[{mode}] {idea['title']} {stage}단계: 유사도 {rec['similarity']}, 통과 {rec['final']['passed']}/{rec['final']['checks']}",
              flush=True)
    out["seconds"] = round(time.time() - t0)
    return out


def table(results: list[dict]) -> str:
    rows = ["| 단계 | 방식 | 세 안 평균 코사인 유사도 (낮을수록 다양) | 규칙 통과 (검사) | 치명 위반 없는 안 | 첫 제안 통과 | 재제안 |",
            "| --- | --- | --- | --- | --- | --- | --- |"]
    for stage in (1, 2):
        for mode, label in (("base", "기존 (3안)"), ("vs", "VS (5후보 → 꼬리 3안)")):
            rs = [r["stages"].get(stage) or r["stages"].get(str(stage)) for r in results if r["mode"] == mode and "error" not in r]
            if not rs:
                continue
            sim = sum(r["similarity"] for r in rs) / len(rs)
            fp = sum(r["final"]["passed"] for r in rs), sum(r["final"]["checks"] for r in rs)
            oc = sum(r["final"]["options_clean"] for r in rs), sum(r["final"]["options"] for r in rs)
            f1 = sum(r["first"]["passed"] for r in rs), sum(r["first"]["checks"] for r in rs)
            rv = sum(r["revisions"] for r in rs)
            rows.append(f"| {stage}단계 {STAGES[stage]['name']} | {label} | {sim:.3f} | {fp[0]}/{fp[1]} | {oc[0]}/{oc[1]} | {f1[0]}/{f1[1]} | {rv}회 |")
    return "\n".join(rows)


def main() -> None:
    ideas = json.loads((ROOT / "examples" / "ideas.json").read_text(encoding="utf-8"))
    jobs = [(n, idea, mode) for n, idea in enumerate(ideas) for mode in ("base", "vs")]
    part = ROOT / "data" / "eval_vs_partial.json"  # 중간 결과 (한도에 걸려 멈춰도 남게)
    done = json.loads(part.read_text(encoding="utf-8")) if part.exists() else []
    have = {(r["title"], r["mode"]) for r in done if "error" not in r}
    results = [r for r in done if "error" not in r]

    def job(a):
        n, idea, mode = a
        if (idea["title"], mode) in have:
            return None
        try:
            r = run_one(n, idea, mode)
        except Exception as ex:  # 한 작품이 실패해도 나머지는 남긴다
            r = {"title": idea["title"], "mode": mode, "error": f"{type(ex).__name__}: {str(ex)[:200]}"}
        results.append(r)
        part.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
        return r

    with ThreadPoolExecutor(max_workers=2) as ex:
        list(ex.map(job, jobs))
    results = [r for r in results if "error" not in r]
    summary = {"model": llm.GEMINI_MODEL if llm.provider() == "gemini" else llm.MODEL, "thinking": llm.GEMINI_THINKING,
               "embed_model": EMBED_MODEL, "table": table(results)}
    (ROOT / "examples" / "eval_vs.json").write_text(json.dumps({"summary": summary, "runs": results}, ensure_ascii=False, indent=1),
                                                     encoding="utf-8")
    print(summary["table"])


if __name__ == "__main__":
    main()
