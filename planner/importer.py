"""0단계: 작가가 이미 가진 자료(캐릭터 시트 hwp, 메모 txt, 써둔 원고)에서 정해진 설정을 뽑는다.

- hwp 는 한글 문서(HWP 5.0)의 BodyText 스트림에서 문단 텍스트만 읽는다.
- 캐릭터 시트 양식의 안내 문구는 지워서, 작가가 실제로 쓴 내용만 남긴다.
- 뽑아낸 캐릭터의 채워진 칸은 이후 단계에서 잠긴 칸으로 취급된다.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

from . import llm
from .schemas import ImportResult

TEMPLATE_LINES = (
    "인물이 세상을 보고 평가하는 관점입니다", "인물이 스스로의 양심에게", "트라우마라고 적었지만",
    "보통은 왼쪽의 두 개의 갭이", "위의 내면묘사에서", "다른 캐릭터 시트의 항목과", "특수능력입니다",
    "기믹입니다", "캐릭터의 성격을 간단히", "캐릭터의 이름을 적습니다", "성별입니다", "내면의 나이는",
    "먼저 나체일 경우", "무조건 한줄입니다", "인물의 자서전에 가깝게",
)


EXTENDED_CONTROLS = {1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23}


def hwp_text(path: Path) -> str:
    import olefile

    f = olefile.OleFileIO(str(path))
    header = f.openstream("FileHeader").read()
    compressed = header[36] & 1
    sections = sorted((e for e in f.listdir() if e[0] == "BodyText"), key=lambda e: int(e[1][7:]))
    out = []
    for sec in sections:
        data = f.openstream(sec).read()
        if compressed:
            data = zlib.decompress(data, -15)
        i = 0
        while i < len(data):
            h = struct.unpack_from("<I", data, i)[0]
            tag, size = h & 0x3FF, (h >> 20) & 0xFFF
            i += 4
            if size == 0xFFF:
                size = struct.unpack_from("<I", data, i)[0]
                i += 4
            rec = data[i:i + size]
            i += size
            if tag == 67:  # HWPTAG_PARA_TEXT
                out_chars, j = [], 0
                while j + 1 < len(rec):
                    c = struct.unpack_from("<H", rec, j)[0]
                    if c < 32:
                        # 확장·인라인 컨트롤은 8글자(16바이트)를 차지한다. 나머지 제어 문자는 1글자.
                        j += 16 if c in EXTENDED_CONTROLS else 2
                        if c in (10, 13):
                            out_chars.append("\n")
                        continue
                    out_chars.append(chr(c))
                    j += 2
                t = "".join(out_chars)
                out.append(t)
    return "\n".join(out)


def text_of(path: Path) -> str:
    if path.suffix.lower() == ".hwp":
        return hwp_text(path)
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp949"):
        try:
            if enc == "utf-16" and not raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
                continue
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def clean_sheet(text: str) -> str:
    return "\n".join(l for l in text.splitlines() if l.strip() and not any(l.strip().startswith(t) for t in TEMPLATE_LINES))


SHEET_LABELS = {
    "이름": "name", "성별": "gender", "나이(외향/내면)": "age_outer", "외모묘사": "appearance",
    "2.성격": "personality", "컨셉한줄요약": "concept_line", "배경": "backstory", "사회관계의특징": "social_relations",
}
SECTION_LABELS = {"내면묘사", "인물이세상을바라보는태도", "인물이자신을바라보는태도", "트라우마", "1.내적동인",
                  "(갈등구조)", "인물과세계사이의갈등", "인물과인물사이의갈등", "3.특수능력", "기믹"}


def parse_sheets(text: str) -> list[dict]:
    """캐릭터 시트 양식(한글)을 규칙으로 읽는다. LLM 없이, 작가가 쓴 칸을 글자 그대로 보존한다.

    양식의 칸 이름 다음 줄부터 다음 칸 이름 전까지를 그 칸의 값으로 본다.
    내면 묘사·갈등 구조 칸은 양식상 칸 이름이 여러 줄로 이어져 값과 구분이 어려워 notes 에 모은다.
    """
    sheets, cur, field = [], None, None
    for raw in clean_sheet(text).splitlines():
        line = raw.strip()
        key = line.replace(" ", "")
        if key.startswith("캐릭터시트"):
            if cur and cur.get("name"):
                sheets.append(cur)
            cur, field = {"notes": ""}, None
            continue
        if cur is None:
            continue
        if key in SHEET_LABELS:
            field = SHEET_LABELS[key]
            continue
        if key in SECTION_LABELS:
            field = "notes"
            continue
        if field:
            cur[field] = (cur.get(field, "") + "\n" + line).strip()
    if cur and cur.get("name"):
        sheets.append(cur)
    return sheets


def merge_characters(llm_chars: list[dict], parsed: list[dict]) -> list[dict]:
    """규칙으로 읽은 시트가 기준. LLM 이 찾은 인물 중 시트에 없는 인물(메모·원고에서 나온 인물)만 덧붙인다."""
    def base(n: str) -> str:
        return n.split()[0] if n else n
    out = []
    names = set()
    for p in parsed:
        match = next((c for c in llm_chars if base(c.get("name", "")) == base(p["name"])), {})
        merged = {**{k: v for k, v in match.items() if v}, **{k: v for k, v in p.items() if v}}
        merged.setdefault("role_guess", match.get("role_guess", "미정"))
        out.append(merged)
        names.add(base(p["name"]))
    out += [c for c in llm_chars if base(c.get("name", "")) not in names]
    return out


def collect(folder: Path, max_chars: int = 60000) -> list[dict]:
    """폴더의 자료를 [{name, kind, text}] 로 모은다. 원고는 앞부분만 쓴다."""
    docs = []
    for p in sorted(folder.iterdir()):
        if p.suffix.lower() not in {".hwp", ".txt", ".md"}:
            continue
        text = text_of(p)
        kind = "캐릭터 시트" if "캐릭터" in p.stem else ("원고" if "화" in p.stem else "메모")
        raw = text
        if kind == "캐릭터 시트":
            text = clean_sheet(text)
        docs.append({"name": p.name, "kind": kind, "text": text, "raw": raw})
    budget = max_chars
    for d in docs:
        d["text"] = d["text"][: max(2000, budget // max(1, len(docs)))]
    return docs


IMPORT_SYSTEM = """당신은 웹소설 편집자입니다. 작가가 연재를 준비하며 쓴 자료를 읽고, 이미 정해진 설정만 정리합니다.
원칙
- 작가가 쓴 것만 옮깁니다. 추측하거나 새로 지어내지 않습니다. 자료에 없는 칸은 빈 문자열로 둡니다.
- 캐릭터 시트의 칸 값은 작가가 쓴 문장을 그대로 옮깁니다 (요약하거나 다듬지 않습니다).
- 원고에서 확인되는 설정(시대, 장소, 빙의·회귀 경위, 인물 관계, 주인공의 과거 등)은 facts 에 근거 구절과 함께 적습니다. 원고와 메모를 꼼꼼히 읽고 10~20개를 뽑습니다.
- 나이 칸에 생년(예: 179년)이 적혀 있으면 그대로 옮깁니다. 이름 칸의 자(字)도 그대로 옮깁니다.
- 기획에 필요하지만 자료에 없는 것(예: 주인공의 트라우마, 결말)은 open_questions 에 적습니다."""


def import_folder(folder: Path) -> ImportResult:
    return import_docs(collect(folder))


def import_docs(docs: list[dict]) -> ImportResult:
    """하이브리드: 캐릭터 시트 칸은 규칙으로 읽고(정확·보존), 원고·메모의 설정은 LLM 이 근거와 함께 뽑는다."""
    body = "\n\n".join(f"### [{d.get('kind', '메모')}] {d['name']}\n{d['text']}" for d in docs)
    result = llm.structured(IMPORT_SYSTEM, f"## 작가 자료\n{body}", ImportResult, mock_key="import")
    parsed = [c for d in docs if d.get("kind") == "캐릭터 시트" for c in parse_sheets(d.get("raw", d["text"]))]
    if parsed:
        merged = merge_characters([c.model_dump() for c in result.characters], parsed)
        result = ImportResult.model_validate({**result.model_dump(), "characters": merged})
    return result
