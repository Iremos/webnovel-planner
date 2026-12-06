"""전체 단계를 자동으로 돌린다 (작가 대신 '실패가 가장 적은 안'을 고른다).

용도
- 예시 결과 만들기:   python scripts/run_pipeline.py --folder "자료폴더" --title ... --record
- 평가:              python scripts/run_pipeline.py --ideas examples/ideas.json --eval
- 작가 선택 지정:     --pick 1=2 (1단계는 2안을 고른 것으로 확정. 지정하지 않은 단계는 위반이 가장 적은 안)
- 작가 필수 설정:     --must-keep "초반 위기는 …" (여러 번)
- Verbalized Sampling: --vs (1·2단계는 후보 5개 + 확률 → 규칙 통과한 꼬리 3안)
- 이전 제안 재사용:   --reuse-from examples/demo_auto_pick.json --reuse-stages 1 (그 단계는 모델을 다시 부르지 않고 이전 제안을 그대로 씀)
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


def run(store: Store, settings: dict, folder: Path | None, record: bool,
        picks: dict[int, int] | None = None, reused: dict[int, dict] | None = None, vs: bool = False,
        import_only: bool = False) -> dict:
    picks, reused = picks or {}, reused or {}
    pid = store.create(settings)
    stats = {"id": pid, "title": settings["title"], "stages": {}, "vs": vs}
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
    if import_only:  # 1단계부터는 웹 화면에서 작가가 직접 고른다
        return stats

    pending = {}
    for stage in STAGES:
        b = store.load(pid)
        prop = reused[stage] if stage in reused else propose(b, stage, vs=vs)
        if stage in picks:
            i = picks[stage] - 1
            if not 0 <= i < len(prop["options"]):
                raise SystemExit(f"{stage}단계에는 {len(prop['options'])}안까지만 있습니다: --pick {stage}={picks[stage]}")
        else:
            i = best_option(prop["reports"])
        first_bad, first_n = fail_rate(prop["first_reports"])
        final_bad, final_n = fail_rate(prop["reports"])
        stats["stages"][stage] = {"first_fail": first_bad, "first_total": first_n, "final_fail": final_bad,
                                  "final_total": final_n, "revisions": prop["revisions"],
                                  "no_prose_fail": sum(1 for rep in prop["reports"] for v in rep
                                                       if v["rule_id"] == "NO-PROSE" and not v["passed"]),
                                  "chosen": i + 1, "picked_by": "작가 지정" if stage in picks else "자동(위반 최소)",
                                  "reused": stage in reused}
        print(f"[{stage}] {STAGES[stage]['name']}: 규칙 위반 {first_bad}/{first_n} → {final_bad}/{final_n}, 재제안 {prop['revisions']}회"
              f", {i + 1}안 선택({'작가 지정' if stage in picks else '자동'}{', 이전 제안 재사용' if stage in reused else ''})", flush=True)
        store.save_proposal(pid, stage, prop)
        pending[stage] = prop
        store.commit_stage(pid, STAGES[stage]["key"], prop["options"][i], summarize_for_memory(stage, prop, i),
                           prop["reports"][i], f"{stage}단계 {STAGES[stage]['name']} 확정 ({'작가 지정' if stage in picks else '자동'}: {i + 1}안)")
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
    ap.add_argument("--pick", action="append", default=[], metavar="단계=안",
                    help="작가가 고른 안을 지정 (예: --pick 1=2). 여러 번 쓸 수 있음")
    ap.add_argument("--must-keep", action="append", default=[], metavar="설정",
                    help="작가가 꼭 지키고 싶은 설정 (작품 설정의 must_keep). 여러 번 쓸 수 있음")
    ap.add_argument("--vs", action="store_true",
                    help="Verbalized Sampling: 1·2단계에서 후보 5개를 확률과 함께 받아, 규칙을 통과한 꼬리 쪽 3안을 고른다")
    ap.add_argument("--import-only", action="store_true",
                    help="자료 가져오기(0단계)만 하고 멈춤. 웹 화면의 '작품 고르기'에서 이어서 진행 (--web 포함)")
    ap.add_argument("--web", action="store_true", help="웹 데모와 같은 DB(data/planner.db)에 저장해 웹에서 열 수 있게")
    ap.add_argument("--reuse-from", type=Path, help="이전 기록(demo_project.json 형식)에서 제안을 가져옴")
    ap.add_argument("--reuse-stages", default="", help="--reuse-from 에서 가져올 단계 (예: 1 또는 1,2)")
    args = ap.parse_args()
    picks = {int(a): int(b) for a, b in (x.split("=") for x in args.pick)}
    reused = {}
    if args.reuse_from:
        prev = json.loads(args.reuse_from.read_text(encoding="utf-8"))["pending"]
        reused = {int(s): prev[s.strip()] for s in args.reuse_stages.split(",") if s.strip()}

    store = Store() if (args.web or args.import_only) else Store(ROOT / "data" / "pipeline.db")
    results = []
    if args.ideas:
        for idea in json.loads(args.ideas.read_text(encoding="utf-8")):
            llm.Usage.reset()
            results.append(run(store, idea, None, False, vs=args.vs))
    else:
        settings = {"title": args.title, "genre": args.genre, "platform": "네이버 시리즈",
                    "target_episodes": args.episodes, "idea": args.idea or "작가 자료 참고", "must_keep": args.must_keep, "avoid": []}
        if args.import_only and not args.folder:
            raise SystemExit("--import-only 에는 --folder 가 필요합니다")
        results.append(run(store, settings, args.folder, args.record, picks, reused, vs=args.vs, import_only=args.import_only))
        if args.web or args.import_only:
            print(f"웹 화면(uvicorn app.main:app)의 '작품 고르기'에서 「{args.title}」을 열면 이어서 진행할 수 있습니다.", flush=True)
    args.out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
