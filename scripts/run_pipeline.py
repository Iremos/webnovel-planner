"""전체 단계를 자동으로 돌린다 (작가 대신 '실패가 가장 적은 안'을 고른다).

용도
- 예시 결과 만들기:   python scripts/run_pipeline.py --folder "자료폴더" --title ... --record
- 평가:              python scripts/run_pipeline.py --ideas examples/ideas.json --eval
--record 는 결과를 examples/demo_project.json(웹의 '예시 보기')과 examples/mock/*.json(키 없는 테스트용)으로 저장한다.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from planner import llm  # noqa: E402
from planner.agent import propose, summarize_for_memory  # noqa: E402
from planner.bible import Store  # noqa: E402
from planner.importer import import_folder  # noqa: E402
from planner.schemas import STAGES  # noqa: E402


def best_option(reports: list[list[dict]]) -> int:
    def score(rep):
        return (sum(not v["passed"] and v["severity"] == "fail" for v in rep),
                sum(not v["passed"] for v in rep))
    return min(range(len(reports)), key=lambda i: score(reports[i]))


def fail_rate(reports: list[list[dict]]) -> tuple[int, int]:
    vs = [v for rep in reports for v in rep]
    return sum(not v["passed"] for v in vs), len(vs)


def run(store: Store, settings: dict, folder: Path | None, record: bool) -> dict:
    pid = store.create(settings)
    stats = {"title": settings["title"], "stages": {}}
    t0 = time.time()
    if folder:
        imp = import_folder(folder)
        b = store.load(pid)
        b["imported"] = imp.model_dump()
        store.replace(pid, b, "agent", f"기존 자료 가져오기: {folder.name}")
        if record:
            (ROOT / "examples" / "mock").mkdir(parents=True, exist_ok=True)
            (ROOT / "examples" / "mock" / "import.json").write_text(imp.model_dump_json(indent=1), encoding="utf-8")
        print(f"[0] 가져오기: 캐릭터 {len(imp.characters)}명, 설정 {len(imp.facts)}개", flush=True)

    pending = {}
    for stage in STAGES:
        b = store.load(pid)
        prop = propose(b, stage)
        i = best_option(prop["reports"])
        first_bad, first_n = fail_rate(prop["first_reports"])
        final_bad, final_n = fail_rate(prop["reports"])
        stats["stages"][stage] = {"first_fail": first_bad, "first_total": first_n, "final_fail": final_bad,
                                  "final_total": final_n, "revisions": prop["revisions"],
                                  "no_prose_fail": sum(1 for rep in prop["reports"] for v in rep
                                                       if v["rule_id"] == "NO-PROSE" and not v["passed"])}
        print(f"[{stage}] {STAGES[stage]['name']}: 규칙 위반 {first_bad}/{first_n} → {final_bad}/{final_n}, 재제안 {prop['revisions']}회", flush=True)
        store.save_proposal(pid, stage, prop)
        pending[stage] = prop
        store.commit_stage(pid, STAGES[stage]["key"], prop["options"][i], summarize_for_memory(stage, prop, i),
                           prop["reports"][i], f"{stage}단계 {STAGES[stage]['name']} 확정 (자동: {i + 1}안)")
        if record:
            schema = STAGES[stage]["schema"]
            data = {"options": prop["options"]} if STAGES[stage]["multi"] else prop["options"][0]
            (ROOT / "examples" / "mock" / f"stage_{stage}.json").write_text(
                schema.model_validate(data).model_dump_json(indent=1), encoding="utf-8")

    stats["seconds"] = round(time.time() - t0)
    stats["input_tokens"], stats["output_tokens"] = llm.Usage.input_tokens, llm.Usage.output_tokens
    stats["cost_usd_if_opus"] = round(llm.Usage.cost_usd(), 2)
    if record:
        demo = {"id": "demo", "bible": store.load(pid), "pending": pending, "versions": store.versions(pid), "stats": stats}
        (ROOT / "examples" / "demo_project.json").write_text(json.dumps(demo, ensure_ascii=False, indent=1), encoding="utf-8")
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", type=Path, help="작가 자료 폴더 (hwp/txt)")
    ap.add_argument("--title", default="예시 작품")
    ap.add_argument("--genre", default="")
    ap.add_argument("--episodes", type=int, default=300)
    ap.add_argument("--idea", default="")
    ap.add_argument("--ideas", type=Path, help="평가용 아이디어 목록 JSON")
    ap.add_argument("--record", action="store_true")
    ap.add_argument("--out", type=Path, default=ROOT / "examples" / "eval_results.json")
    args = ap.parse_args()

    store = Store(ROOT / "data" / "pipeline.db")
    results = []
    if args.ideas:
        for idea in json.loads(args.ideas.read_text(encoding="utf-8")):
            llm.Usage.reset()
            results.append(run(store, idea, None, False))
    else:
        settings = {"title": args.title, "genre": args.genre, "platform": "네이버 시리즈",
                    "target_episodes": args.episodes, "idea": args.idea or "작가 자료 참고", "must_keep": [], "avoid": []}
        results.append(run(store, settings, args.folder, args.record))
    args.out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
