"""스토리 바이블: 작품 하나의 모든 결정을 담는 JSON 문서.

- 모든 단계는 바이블만 읽고 쓴다 (단일 원천).
- 바뀔 때마다 버전을 남긴다 (SQLite).
- 작가가 고친 칸은 잠긴다. 에이전트의 쓰기는 잠긴 경로와 그 하위를 건드리지 못한다.
- 작가가 고른 안과 버린 안을 기록해 다음 제안에 반영한다 (작가 취향 메모리).
"""
from __future__ import annotations

import copy
import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "planner.db"


class LockedError(PermissionError):
    pass


APPEND = "+"  # 'settings.must_keep[+]' 처럼 쓰면 목록 끝에 덧붙인다


def parse_path(path: str) -> list[str | int]:
    """'cast.protagonist.backstory[0].event' -> ['cast','protagonist','backstory',0,'event']"""
    out: list[str | int] = []
    for part in path.replace("]", "").split("."):
        if not part:
            continue
        name, *idx = part.split("[")
        if name:
            out.append(name)
        out.extend(APPEND if i == APPEND else int(i) for i in idx)
    return out


def resolve_append(doc: Any, path: str) -> str:
    """'a.b[+]' 를 지금 목록 길이로 바꾼 실제 경로('a.b[3]')로 돌려준다. 잠금·버전 기록에 실제 경로를 남기기 위해."""
    if "[+]" not in path:
        return path
    head, tail = path.split("[+]", 1)
    try:
        cur = get_at(doc, head)
    except (KeyError, IndexError, TypeError):
        cur = None
    n = len(cur) if isinstance(cur, list) else 0
    return resolve_append(doc, f"{head}[{n}]{tail}")


def get_at(doc: Any, path: str) -> Any:
    cur = doc
    for k in parse_path(path):
        cur = cur[k]
    return cur


def set_at(doc: Any, path: str, value: Any) -> None:
    keys = parse_path(resolve_append(doc, path))
    cur = doc
    for k, nxt in zip(keys, keys[1:]):
        if isinstance(k, int):
            if k == len(cur):
                cur.append([] if isinstance(nxt, int) or nxt == APPEND else {})
            cur = cur[k]
        else:
            if k not in cur or cur[k] is None:
                cur[k] = [] if isinstance(nxt, int) or nxt == APPEND else {}
            cur = cur[k]
    last = keys[-1]
    if isinstance(cur, list) and (last == APPEND or last == len(cur)):
        cur.append(value)
    else:
        cur[last] = value


def is_locked(locks: list[str], path: str) -> str | None:
    """path 자신이나 그 상위·하위 경로가 잠겨 있으면 그 잠금 경로를 돌려준다."""
    p = parse_path(path)
    for lock in locks:
        lp = parse_path(lock)
        n = min(len(lp), len(p))
        if lp[:n] == p[:n]:
            return lock
    return None


def empty_bible(settings: dict) -> dict:
    return {
        "settings": settings,
        "imported": None,
        "selling_point": None,
        "logline": None,
        "cast": None,
        "synopsis": None,
        "structure": None,
        "parts": None,
        "opening": None,
        "locks": [],
        "author_memory": [],  # {"stage", "chosen", "rejected", "feedback"}
        "stage_reports": {},  # 단계별 마지막 검수 결과
    }


class Store:
    def __init__(self, path: Path = DB_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS project (id TEXT PRIMARY KEY, title TEXT, created REAL);
            CREATE TABLE IF NOT EXISTS version (
              project TEXT, no INTEGER, created REAL, actor TEXT, note TEXT, bible TEXT,
              PRIMARY KEY (project, no));
            CREATE TABLE IF NOT EXISTS proposal (
              project TEXT, stage INTEGER, created REAL, payload TEXT,
              PRIMARY KEY (project, stage));
            CREATE TABLE IF NOT EXISTS session (id TEXT PRIMARY KEY, last_seen REAL);
            """
        )
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(project)")}
        if "owner" not in cols:  # 공개 데모: 방문자(브라우저)별로 작품을 나눈다. 예전 DB 는 칸만 덧붙임
            self.db.execute("ALTER TABLE project ADD COLUMN owner TEXT DEFAULT ''")
            self.db.commit()

    # -------------------------------------------------- projects / versions
    def create(self, settings: dict, owner: str = "") -> str:
        pid = uuid.uuid4().hex[:16]
        self.db.execute("INSERT INTO project (id, title, created, owner) VALUES (?,?,?,?)",
                        (pid, settings.get("title", ""), time.time(), owner))
        self._save(pid, empty_bible(settings), "system", "작품 생성")
        return pid

    def list(self, owner: str | None = None) -> list[dict]:
        """owner 를 주면 그 방문자의 작품만."""
        q, args = "SELECT id, title, created FROM project", ()
        if owner is not None:
            q, args = q + " WHERE owner = ?", (owner,)
        rows = self.db.execute(q + " ORDER BY created DESC", args).fetchall()
        return [{"id": r[0], "title": r[1], "created": r[2]} for r in rows]

    def owner_of(self, pid: str) -> str | None:
        r = self.db.execute("SELECT owner FROM project WHERE id = ?", (pid,)).fetchone()
        return None if r is None else (r[0] or "")

    # -------------------------------------------------- 공개 데모 세션
    def touch_session(self, sid: str, now: float | None = None) -> None:
        self.db.execute("INSERT INTO session VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET last_seen = excluded.last_seen",
                        (sid, now or time.time()))
        self.db.commit()

    def delete_idle_sessions(self, before: float) -> int:
        """마지막 요청이 before 보다 오래된 세션과 그 작품(버전·제안 포함)을 지운다. 지운 작품 수."""
        sids = [r[0] for r in self.db.execute("SELECT id FROM session WHERE last_seen < ?", (before,))]
        n = 0
        for sid in sids:
            pids = [r[0] for r in self.db.execute("SELECT id FROM project WHERE owner = ?", (sid,))]
            for pid in pids:
                self.db.execute("DELETE FROM version WHERE project = ?", (pid,))
                self.db.execute("DELETE FROM proposal WHERE project = ?", (pid,))
                self.db.execute("DELETE FROM project WHERE id = ?", (pid,))
            self.db.execute("DELETE FROM session WHERE id = ?", (sid,))
            n += len(pids)
        self.db.commit()
        return n

    def load(self, pid: str) -> dict:
        row = self.db.execute(
            "SELECT bible FROM version WHERE project=? ORDER BY no DESC LIMIT 1", (pid,)).fetchone()
        if row is None:
            raise KeyError(pid)
        return json.loads(row[0])

    def versions(self, pid: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT no, created, actor, note FROM version WHERE project=? ORDER BY no", (pid,)).fetchall()
        return [{"no": r[0], "created": r[1], "actor": r[2], "note": r[3]} for r in rows]

    def load_version(self, pid: str, no: int) -> dict:
        row = self.db.execute("SELECT bible FROM version WHERE project=? AND no=?", (pid, no)).fetchone()
        return json.loads(row[0])

    def _save(self, pid: str, bible: dict, actor: str, note: str) -> int:
        row = self.db.execute("SELECT COALESCE(MAX(no), 0) FROM version WHERE project=?", (pid,)).fetchone()
        no = row[0] + 1
        self.db.execute("INSERT INTO version VALUES (?,?,?,?,?,?)",
                        (pid, no, time.time(), actor, note, json.dumps(bible, ensure_ascii=False)))
        self.db.commit()
        return no

    # -------------------------------------------------- writes
    def author_set(self, pid: str, path: str, value: Any, lock: bool = True) -> dict:
        """작가가 고친 값. 기본으로 잠근다."""
        b = self.load(pid)
        path = resolve_append(b, path)
        set_at(b, path, value)
        if lock and path not in b["locks"]:
            b["locks"].append(path)
        self._save(pid, b, "author", f"작가 수정: {path}")
        return b

    def set_lock(self, pid: str, path: str, locked: bool) -> dict:
        b = self.load(pid)
        if locked and path not in b["locks"]:
            b["locks"].append(path)
        if not locked:
            b["locks"] = [l for l in b["locks"] if l != path]
        self._save(pid, b, "author", ("잠금: " if locked else "잠금 해제: ") + path)
        return b

    def agent_set(self, pid: str, path: str, value: Any, reason: str) -> dict:
        """에이전트의 쓰기. 잠긴 경로는 거부한다."""
        b = self.load(pid)
        path = resolve_append(b, path)
        hit = is_locked(b["locks"], path)
        if hit:
            raise LockedError(f"'{path}' 는 작가가 잠근 '{hit}' 와 겹쳐서 바꿀 수 없습니다")
        set_at(b, path, value)
        self._save(pid, b, "agent", f"에이전트 수정: {path} ({reason})")
        return b

    def commit_stage(self, pid: str, key: str, value: Any, memory: dict, report: list, note: str) -> dict:
        """작가가 단계 결과를 확정. 잠긴 하위 칸은 작가 값으로 되돌린다."""
        b = self.load(pid)
        old = copy.deepcopy(b.get(key))
        b[key] = value
        for lock in b["locks"]:
            lp = parse_path(lock)
            if lp and lp[0] == key and old is not None:
                try:
                    set_at(b, lock, get_at({key: old}, lock))
                except (KeyError, IndexError, TypeError):
                    pass
        b["author_memory"].append(memory)
        b["stage_reports"][key] = report
        self._save(pid, b, "author", note)
        return b

    def replace(self, pid: str, bible: dict, actor: str, note: str) -> None:
        self._save(pid, bible, actor, note)

    # -------------------------------------------------- pending proposals
    def save_proposal(self, pid: str, stage: int, payload: dict) -> None:
        self.db.execute("INSERT OR REPLACE INTO proposal VALUES (?,?,?,?)",
                        (pid, stage, time.time(), json.dumps(payload, ensure_ascii=False)))
        self.db.commit()

    def load_proposal(self, pid: str, stage: int) -> dict | None:
        row = self.db.execute("SELECT payload FROM proposal WHERE project=? AND stage=?", (pid, stage)).fetchone()
        return json.loads(row[0]) if row else None
