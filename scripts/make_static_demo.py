"""허깅페이스 Static Space 에 올릴 '재생 데모' 폴더를 만든다. 서버 없이 열린다. 기본: 저장소 옆 webnovel-planner-demo/

    python scripts/make_static_demo.py
    python scripts/make_static_demo.py --out 경로

웹 화면(app/static)을 그대로 쓰되 index.html 에 window.STATIC_DEMO 를 켜서
예시 대화 재생과 예시 작품(방통) 보드만 동작하게 한다. 데이터는 data/*.json 으로 같이 넣고,
예시 작품의 완성도(completeness)는 서버 대신 여기서 미리 계산해 둔다.
키 입력·새 작품·자료 올리기는 숨기고, 'GitHub 에서 받아 로컬 실행' 안내와 저장소 링크를 보여 준다.
폴더가 Space 저장소를 clone 한 것이면 .git 과 .gitattributes 는 그대로 둔다.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from planner.guide import completeness  # noqa: E402

STATIC = ROOT / "app" / "static"
DEFAULT_OUT = ROOT.parent / "webnovel-planner-demo"
KEEP = {".git", ".gitattributes"}
README = """---
title: 웹소설 기획 초안 에이전트 (재생 데모)
emoji: 📚
colorFrom: blue
colorTo: green
sdk: static
app_file: index.html
pinned: false
license: apache-2.0
short_description: 키 없이 보는 웹소설 기획 에이전트 예시 대화·예시 작품
---

# 웹소설 기획 초안 에이전트 · 재생 데모

본문은 쓰지 않고, 셀링포인트부터 초반 6화 장면 구성까지 기획안을 선택지와 근거로 제안하는 에이전트의 **재생 데모**입니다.
서버 없이 열리는 정적 페이지라 모델을 부르지 않습니다.

- **예시 대화 재생**: 미리 기록한 기획 대화를 한 단계씩 다시 보여 줍니다.
- **예시 작품 보기**: 삼국지 방통 예시 작품의 기획 보드(셀링포인트·인물·300화 타임라인·에피소드·시놉시스)를 읽기 전용으로 봅니다.

내 아이디어로 기획하려면 [GitHub 저장소](https://github.com/Iremos/webnovel-planner)에서 받아 내 키(Gemini 무료 키 또는 Claude 키)로 로컬에서 실행하세요.
"""


def make(out: Path = DEFAULT_OUT) -> Path:
    out = out.resolve()
    if out == ROOT or ROOT in out.parents:
        raise SystemExit("데모 폴더는 저장소 밖에 두세요")
    out.mkdir(parents=True, exist_ok=True)
    for p in out.iterdir():
        if p.name in KEEP:
            continue
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/static/style.css"', 'href="style.css"')
    html = html.replace('<script src="/static/app.js"></script>', '<script>window.STATIC_DEMO = true;</script>\n<script src="app.js"></script>')
    assert "/static/" not in html, "index.html 에 서버 경로가 남았습니다"
    (out / "index.html").write_text(html, encoding="utf-8")
    shutil.copy2(STATIC / "app.js", out / "app.js")
    shutil.copy2(STATIC / "style.css", out / "style.css")
    (out / "data").mkdir()
    project = json.loads((ROOT / "examples" / "demo_project.json").read_text(encoding="utf-8"))
    project["completeness"] = completeness(project["bible"], project.get("pending"))
    project["readonly"] = True
    (out / "data" / "demo_project.json").write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
    shutil.copy2(ROOT / "examples" / "demo_session.json", out / "data" / "demo_session.json")
    (out / "README.md").write_text(README, encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    out = make(ap.parse_args().out)
    files = [p for p in out.rglob("*") if p.is_file() and ".git" not in p.relative_to(out).parts]
    print(f"wrote {out} ({len(files)} files, {sum(p.stat().st_size for p in files) / 1e6:.1f} MB)")
