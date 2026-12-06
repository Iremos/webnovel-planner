"""허깅페이스 Space(Gradio SDK · ZeroGPU)에 올릴 폴더를 만든다. 기본: 저장소 옆 webnovel-planner-space/

    python scripts/make_space.py
    python scripts/make_space.py --out 경로

담는 것: 루트 app.py(Gradio 로 FastAPI 앱을 감싸는 진입점), webapp/(저장소의 app/ 패키지: 웹 화면 + API),
planner/, 예시 작품·예시 대화 기록, requirements(테스트 도구 빼고 gradio·spaces 추가),
Space 머리말(sdk: gradio, app_file: app.py)이 붙은 README.
작가 자료 원본, 평가 결과, 테스트, data/ 는 넣지 않는다.
폴더가 Space 저장소를 clone 한 것이면 .git 과 .gitattributes 는 그대로 두고 나머지만 새로 채운다.
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy" / "hf-space"
DEFAULT_OUT = ROOT.parent / "webnovel-planner-space"
EXAMPLES = ["demo_session.json", "demo_project.json"]  # 키 없이 보는 '예시 대화 재생'·'예시 작품'
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "__main__.py")
KEEP = {".git", ".gitattributes"}
GRADIO_VERSION = "6.33.0"

FRONT = {"title": "웹소설 기획 초안 에이전트", "emoji": "📚", "colorFrom": "blue", "colorTo": "green",
         "sdk": "gradio", "sdk_version": GRADIO_VERSION, "python_version": '"3.12"', "app_file": "app.py",
         "pinned": "false", "license": "apache-2.0",
         "short_description": "본문은 쓰지 않는 웹소설 기획 에이전트 (BYOK)"}
EXTRA_REQS = [f"gradio=={GRADIO_VERSION}", "spaces"]


def front_matter() -> str:
    return "---\n" + "".join(f"{k}: {v}\n" for k, v in FRONT.items()) + "---\n\n"


def make(out: Path = DEFAULT_OUT) -> Path:
    out = out.resolve()
    if out == ROOT or ROOT in out.parents:
        raise SystemExit("Space 폴더는 저장소 밖에 두세요")
    out.mkdir(parents=True, exist_ok=True)
    for p in out.iterdir():  # 지난번 결과를 비운다 (.git · .gitattributes 제외)
        if p.name in KEEP:
            continue
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    shutil.copytree(ROOT / "app", out / "webapp", ignore=SKIP)  # 루트 app.py 와 이름이 겹치지 않게
    shutil.copytree(ROOT / "planner", out / "planner", ignore=SKIP)
    (out / "examples").mkdir()
    for f in EXAMPLES:
        shutil.copy2(ROOT / "examples" / f, out / "examples" / f)
    shutil.copy2(DEPLOY / "app.py", out / "app.py")
    body = (DEPLOY / "README.body.md").read_text(encoding="utf-8")
    (out / "README.md").write_text(front_matter() + body, encoding="utf-8")
    reqs = [r for r in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
            if r.strip() and not r.startswith("pytest")]
    (out / "requirements.txt").write_text("\n".join(reqs + EXTRA_REQS) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    out = make(ap.parse_args().out)
    files = [p for p in out.rglob("*") if p.is_file() and ".git" not in p.relative_to(out).parts]
    size = sum(p.stat().st_size for p in files)
    print(f"wrote {out} ({len(files)} files, {size / 1e6:.1f} MB)")
