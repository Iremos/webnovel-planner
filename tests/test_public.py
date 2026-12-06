"""공개 데모 모드(PLANNER_PUBLIC=1, 허깅페이스 Space).

- 세션(X-Session) 격리, 예시 작품·예시 대화는 읽기 전용, 오래된 세션 정리
- 방문자 키(X-LLM-Key)가 로그·에러 메시지·DB 어디에도 남지 않음
- 자료 올리기 (hwp·txt·md, 파일당 5MB)
- Space 폴더 만들기
"""
import json
import logging
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from app import main  # noqa: E402
from planner.bible import Store  # noqa: E402

A, B = "a" * 32, "b" * 32
SETTINGS = {"title": "공개 테스트", "genre": "판타지", "idea": "한 줄"}


@pytest.fixture
def db(tmp_path):
    return tmp_path / "public.db"


@pytest.fixture
def client(monkeypatch, db):
    monkeypatch.setattr(main, "PUBLIC", True)
    monkeypatch.setattr(main, "store", Store(db))
    monkeypatch.delenv("PLANNER_MOCK", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "server-key-should-not-be-used")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "server-key-should-not-be-used")
    return TestClient(main.app, raise_server_exceptions=False)


def new_project(client, sid=A):
    return client.post("/api/projects", json=SETTINGS, headers={"X-Session": sid}).json()["id"]


# ---------------------------------------------------------------- 세션 격리

def test_sessions_see_only_their_projects(client):
    pid = new_project(client, A)
    assert [p["id"] for p in client.get("/api/projects", headers={"X-Session": A}).json()] == [pid]
    assert client.get("/api/projects", headers={"X-Session": B}).json() == []
    for method, url, body in [("GET", f"/api/projects/{pid}", None),
                              ("PATCH", f"/api/projects/{pid}/bible", {"path": "settings.idea", "value": "x"}),
                              ("POST", f"/api/projects/{pid}/guide", {}),
                              ("POST", f"/api/projects/{pid}/stages/1/propose", {}),
                              ("GET", f"/api/projects/{pid}/versions/1", None)]:
        assert client.request(method, url, json=body, headers={"X-Session": B}).status_code == 404, url
    assert client.get(f"/api/projects/{pid}", headers={"X-Session": A}).status_code == 200


def test_session_id_required(client):
    assert client.get("/api/projects").status_code == 400
    assert client.get("/api/projects", headers={"X-Session": "../etc"}).status_code == 400


def test_examples_are_read_only_for_everyone(client):
    d = client.get("/api/demo").json()  # 세션 ID 없이도 보임
    assert d["readonly"] is True and "progress" in d["completeness"]
    assert client.get("/api/demo_session").status_code == 200
    # 예시는 DB 에 없으므로 어떤 세션도 쓸 수 없다
    for sid in (A, B):
        assert client.patch(f"/api/projects/{d['id']}/bible", json={"path": "settings.idea", "value": "x"},
                            headers={"X-Session": sid}).status_code == 404
    assert client.put("/api/demo", json={}).status_code == 405


def test_idle_sessions_are_swept(client, monkeypatch):
    old, fresh = new_project(client, A), new_project(client, B)
    main.store.touch_session(A, now=1.0)  # A 는 오래전에 마지막으로 옴
    monkeypatch.setattr(main, "_last_sweep", [0.0])
    assert main.sweep_sessions() == 1
    assert main.store.owner_of(old) is None and main.store.owner_of(fresh) == B
    assert main.sweep_sessions() == 0  # 10분 안에는 다시 돌지 않음


def test_public_db_in_temp(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "PUBLIC", True)
    monkeypatch.delenv("PLANNER_DB", raising=False)
    import tempfile
    assert Path(tempfile.gettempdir()) in main._db_path().parents
    monkeypatch.setenv("PLANNER_DB", str(tmp_path / "x.db"))
    assert main._db_path() == tmp_path / "x.db"


def test_local_mode_lists_all(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "PUBLIC", False)
    monkeypatch.setattr(main, "store", Store(tmp_path / "local.db"))
    c = TestClient(main.app)
    c.post("/api/projects", json=SETTINGS)
    assert len(c.get("/api/projects").json()) == 1


# ---------------------------------------------------------------- 키가 남지 않는다

def test_server_keys_never_used(client):
    cfg = client.get("/api/config").json()
    assert cfg["public"] is True and cfg["server_key"] == {"claude": False, "gemini": False}
    pid = new_project(client)
    r = client.post(f"/api/projects/{pid}/stages/1/propose", json={}, headers={"X-Session": A, "X-LLM-Provider": "gemini"})
    assert r.status_code == 401


def test_key_not_in_logs_errors_or_db(client, monkeypatch, db, caplog, capfd):
    key = "test-key-" + uuid.uuid4().hex  # 실제 키 모양이 아니어도 가려야 한다
    look_alike = "AIza" + uuid.uuid4().hex[:35]
    caplog.set_level(logging.DEBUG)
    H = {"X-Session": A, "X-LLM-Provider": "gemini"}
    pid = new_project(client)

    # 1) 모델 호출이 실패하며 SDK 가 메시지에 키를 넣은 경우 → 502, 메시지에서 가림
    def leaky(*a, **kw):
        from planner import llm
        raise RuntimeError(f"400 API key not valid: {llm.REQUEST_API_KEY.get()} / {look_alike}")
    monkeypatch.setattr(main, "propose", leaky)
    r = client.post(f"/api/projects/{pid}/stages/1/propose", json={}, headers={**H, "X-LLM-Key": key})
    assert r.status_code == 502 and key not in r.text and look_alike not in r.text and "***" in r.text

    # 2) 예상 못 한 오류 → 500, 응답에는 일반 문구만, 로그에는 가린 메시지
    def boom(*a, **kw):
        raise ValueError(f"unexpected {key}")
    monkeypatch.setattr(main, "guide", boom)
    monkeypatch.setattr(main, "rule_based", boom)  # 안내는 실패하면 코드 안내로 넘어가므로 그것도 실패시킨다
    r = client.post(f"/api/projects/{pid}/guide", json={}, headers={**H, "X-LLM-Key": key})
    assert r.status_code == 500 and key not in r.text

    # 3) 정상 흐름(목 응답)에서 키를 보내도 DB 에는 남지 않음
    monkeypatch.undo()
    monkeypatch.setattr(main, "PUBLIC", True)
    monkeypatch.setattr(main, "store", Store(db))
    monkeypatch.setenv("PLANNER_MOCK", "1")
    for stage in (1, 2):
        assert client.post(f"/api/projects/{pid}/stages/{stage}/propose", json={}, headers={**H, "X-LLM-Key": key}).status_code == 200
        assert client.post(f"/api/projects/{pid}/stages/{stage}/choose", json={"option": 0}, headers={**H, "X-LLM-Key": key}).status_code == 200
    up = client.post(f"/api/projects/{pid}/import", files=[("files", ("메모.txt", "형주가 배경".encode(), "text/plain"))],
                     headers={**H, "X-LLM-Key": key})
    assert up.status_code == 200

    raw = db.read_bytes() + b"".join(p.read_bytes() for p in db.parent.glob(db.name + "-*"))
    assert key.encode() not in raw and look_alike.encode() not in raw
    out = capfd.readouterr()
    logs = caplog.text + out.out + out.err
    assert key not in logs and look_alike not in logs
    assert "ValueError" in caplog.text  # 오류 자체는 기록됨 (키만 가림)


def test_key_does_not_carry_over_to_next_request(client, monkeypatch):
    seen = []
    from planner import llm

    def spy(*a, **kw):
        seen.append(llm.REQUEST_API_KEY.get())
        return {"options": [], "reports": [], "first_reports": [], "revisions": 0}
    monkeypatch.setattr(main, "propose", spy)
    pid = new_project(client)
    client.post(f"/api/projects/{pid}/stages/1/propose", json={}, headers={"X-Session": A, "X-LLM-Key": "k1"})
    r = client.post(f"/api/projects/{pid}/stages/1/propose", json={}, headers={"X-Session": A})
    assert seen == ["k1"] and r.status_code == 401


# ---------------------------------------------------------------- 자료 올리기

def test_upload_limits(client):
    pid = new_project(client)
    H = {"X-Session": A, "X-LLM-Key": "k"}
    big = ("files", ("원고 1화.txt", b"x" * (main.MAX_FILE + 1), "text/plain"))
    assert client.post(f"/api/projects/{pid}/import", files=[big], headers=H).status_code == 413
    exe = ("files", ("a.exe", b"MZ", "application/octet-stream"))
    assert client.post(f"/api/projects/{pid}/import", files=[exe], headers=H).status_code == 400
    ok = ("files", ("메모.txt", "설정".encode(), "text/plain"))
    assert client.post(f"/api/projects/{pid}/import", files=[ok], headers={"X-Session": A}).status_code == 401  # 키 필요
    assert client.post(f"/api/projects/{pid}/import", files=[ok], headers={"X-Session": B, "X-LLM-Key": "k"}).status_code == 404


def test_upload_imports_with_mock(client, monkeypatch):
    monkeypatch.setenv("PLANNER_MOCK", "1")
    pid = new_project(client)
    r = client.post(f"/api/projects/{pid}/import", headers={"X-Session": A},
                    files=[("files", ("캐릭터 시트.txt", "이름: 방통".encode(), "text/plain")),
                           ("files", ("메모.md", "형주".encode(), "text/markdown"))])
    assert r.status_code == 200 and r.json()["files"] == ["캐릭터 시트.txt", "메모.md"]
    b = client.get(f"/api/projects/{pid}", headers={"X-Session": A}).json()["bible"]
    assert b["imported"]["characters"]


# ---------------------------------------------------------------- Space 폴더

def _names(out):
    return {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}


def _front(out):
    return (out / "README.md").read_text(encoding="utf-8").split("---")[1]


def test_make_space(tmp_path):
    import make_space
    out = tmp_path / "space"
    (out / ".git").mkdir(parents=True)
    (out / ".git" / "HEAD").write_text("ref")
    (out / ".gitattributes").write_text("*.bin filter=lfs")
    (out / "old.txt").write_text("지난번")
    make_space.make(out)
    names = _names(out)
    assert {"app.py", "README.md", "requirements.txt", "webapp/main.py", "webapp/static/index.html", "planner/agent.py",
            "examples/demo_session.json", "examples/demo_project.json"} <= names
    # 루트 app.py 와 겹치지 않게 웹 앱 패키지는 webapp/ 로 들어가고, Docker 파일은 없다
    assert not any(n.startswith(("app/", "tests/", "data/", "scripts/", "docs/", "deploy/")) for n in names)
    assert "Dockerfile" not in names and "webapp/__main__.py" not in names
    assert {".git/HEAD", ".gitattributes"} <= names and "old.txt" not in names  # clone 한 Space 저장소 파일은 남김
    reqs = (out / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert "pytest" not in "".join(reqs) and any(r.startswith("gradio") for r in reqs) and "spaces" in reqs
    head = _front(out)
    assert "sdk: gradio" in head and "app_file: app.py" in head and "sdk_version:" in head
    entry = (out / "app.py").read_text(encoding="utf-8")
    assert "from webapp.main import app" in entry and "mount_gradio_app" in entry and 'path="/gradio"' in entry
    assert "@spaces.GPU" in entry and 'setdefault("PLANNER_PUBLIC", "1")' in entry and '"7860"' in entry
    assert "ssr_mode=False" in entry  # Space 의 GRADIO_SSR_MODE=True 그대로면 Node 서버가 7860 을 먼저 잡는다
    with pytest.raises(SystemExit):
        make_space.make(ROOT / "inside")


def test_static_path_independent_of_package_name():
    assert main.STATIC == Path(main.__file__).resolve().parent / "static" and (main.STATIC / "index.html").exists()


def test_make_static_demo(tmp_path):
    import make_static_demo
    out = tmp_path / "demo"
    (out / ".git").mkdir(parents=True)
    (out / "old.txt").write_text("지난번")
    make_static_demo.make(out)
    names = _names(out)
    assert {"index.html", "app.js", "style.css", "README.md", "data/demo_project.json", "data/demo_session.json"} <= names
    assert "old.txt" not in names and not any(n.endswith(".py") for n in names)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "window.STATIC_DEMO = true" in html and 'src="app.js"' in html and "/static/" not in html
    assert 'id="staticNote"' in html and "github.com/Iremos/webnovel-planner" in html
    js = (out / "app.js").read_text(encoding="utf-8")
    assert "data/demo_project.json" in js and "data/demo_session.json" in js
    project = json.loads((out / "data" / "demo_project.json").read_text(encoding="utf-8"))
    assert project["readonly"] is True and "progress" in project["completeness"]
    assert "sdk: static" in _front(out) and "app_file: index.html" in _front(out)
    with pytest.raises(SystemExit):
        make_static_demo.make(ROOT / "inside")
