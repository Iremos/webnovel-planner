"""단계별 출력 형식.

에이전트는 본문(대사·서술)을 쓰지 않는다. 그래서 여기 정의된 어떤 형식에도
'본문' 칸이 없고, 장면은 한 줄 요약까지만 담는다.
필드 설명(description)은 그대로 모델에게 전달되는 작성 지침이기도 하다.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------- 0. 입력

class ProjectSettings(BaseModel):
    title: str = Field(description="가제")
    genre: str = Field(description="장르 (예: 현대 판타지, 로맨스 판타지, 무협)")
    platform: str = Field(default="네이버 시리즈", description="연재 플랫폼")
    target_episodes: int = Field(default=300, ge=30, le=2000, description="목표 회차 수")
    idea: str = Field(description="작가의 아이디어 메모 (자유 형식)")
    must_keep: list[str] = Field(default_factory=list, description="꼭 지키고 싶은 설정이나 장면")
    avoid: list[str] = Field(default_factory=list, description="피하고 싶은 전개나 소재")


# ---------------------------------------------------------------- 1. 셀링포인트

class SellingPoint(BaseModel):
    headline: str = Field(description="셀링포인트를 한 문장으로")
    core_fantasy: str = Field(description="독자가 이 작품에서 대리 체험하는 핵심 판타지")
    reader_payoffs: list[str] = Field(description="독자가 기대하고 환호할 사이다·보상 포인트 3~5개")
    tropes: list[str] = Field(description="활용하는 장르 문법·클리셰 (예: 회귀, 빙의, 계약 결혼)")
    differentiator: str = Field(description="같은 장르 작품과 다른 점")
    target_reader: str = Field(description="주 독자층과 그들이 원하는 것")
    why: str = Field(description="이 안을 제안하는 근거 (작가 아이디어의 어느 부분에서 나왔는지)")
    prob: float = Field(default=0.0, description="Verbalized Sampling 일 때만: 이 아이디어에 대해 이 안이 나올 확률(0~1). 기본 모드에서는 0")


class SellingPointOptions(BaseModel):
    options: list[SellingPoint] = Field(description="서로 방향이 다른 셀링포인트 3안")


# ---------------------------------------------------------------- 2. 로그라인·전체 줄거리

class LoglineOption(BaseModel):
    logline: str = Field(description="로그라인: 상상력을 자극하는 한 줄. 결말(결)은 빼고 '어떻게 될까'를 남긴다")
    full_plot: str = Field(description="전체 줄거리: 작품 전체의 기승전결을 결말까지 한 줄로 축약")
    why: str = Field(description="선택한 셀링포인트와 어떻게 연결되는지")
    prob: float = Field(default=0.0, description="Verbalized Sampling 일 때만: 이 아이디어에 대해 이 안이 나올 확률(0~1). 기본 모드에서는 0")


class LoglineOptions(BaseModel):
    options: list[LoglineOption] = Field(description="로그라인·전체 줄거리 3안")


# Verbalized Sampling (arXiv 2510.01171): 후보 5개를 확률과 함께 말로 뽑게 해서 분포의 꼬리까지 보게 한다
VS_POOL = 5


class SellingPointPool(BaseModel):
    options: list[SellingPoint] = Field(description=f"셀링포인트 후보 {VS_POOL}개. 각 후보의 prob 은 이 아이디어에 대해 그 안이 나올 확률, 합은 1")


class LoglinePool(BaseModel):
    options: list[LoglineOption] = Field(description=f"로그라인·전체 줄거리 후보 {VS_POOL}개. 각 후보의 prob 은 그 안이 나올 확률, 합은 1")


# ---------------------------------------------------------------- 3. 인물 설계 (캐릭터 시트)

InnerKey = Literal["view_of_world", "view_of_self", "trauma"]


class BackstoryEvent(BaseModel):
    event: str = Field(description="인물이 겪은 과거 사건 한 줄")
    explains: list[InnerKey] = Field(
        description="이 사건이 원인이 된 내면 묘사 항목. 배경의 모든 사건은 반드시 하나 이상의 내면 항목을 설명해야 한다")


class InnerSelf(BaseModel):
    view_of_world: str = Field(description="인물이 세상을 바라보는 태도. 인물의 입장에서 쓴 한 문장 (예: '세상은 쓰레기야!')")
    view_of_self: str = Field(description="인물이 양심에게 솔직하게 답하는 자기 자신에 대한 태도")
    trauma: str = Field(description="트라우마(심리학적 콤플렉스). 인물의 모든 행동의 근원적 이유")
    gap: str = Field(description="세상을 보는 태도와 자신을 보는 태도 사이의 심리적 틈")


class ConflictWithPerson(BaseModel):
    with_name: str = Field(description="갈등 상대 인물 이름")
    incompatible_point: str = Field(description="두 인물의 시트에서 양립할 수 없는 항목과 그 이유")


class WebnovelPoints(BaseModel):
    cider_points: list[str] = Field(description="독자가 환호할 사이다 포인트")
    charm_points: list[str] = Field(description="매력 포인트")
    secrets: list[str] = Field(description="숨겨진 비밀·떡밥")
    growth_arc: str = Field(description="성장 곡선: 시작 상태에서 끝 상태까지")


class CharacterSheet(BaseModel):
    role: Literal["주인공", "반동인물", "조연"]
    archetype: str = Field(default="", description="반동인물일 때 '대립형' 또는 '거울형', 그 외에는 빈칸")
    name: str
    gender: str
    age_outer: str = Field(description="외향 나이")
    age_inner: str = Field(description="내면 나이(심리적 정신연령)와 그 이유")
    appearance: str = Field(description="체격, 머리칼, 눈동자, 특이사항, 옷과 장신구. 외모가 내면을 드러내도록")
    personality: str = Field(description="성격 간단히")
    concept_line: str = Field(description="컨셉 한줄. 무조건 한 문장, 짧고 명확하게 (예: '깍쟁이 도둑고양이')")
    speech_style: str = Field(description="말투의 특징을 설명 (실제 대사 예문은 쓰지 않는다)")
    backstory: list[BackstoryEvent] = Field(description="자서전에 가까운 배경 사건들")
    inner: InnerSelf
    conflict_with_world: str = Field(description="세상을 보는 태도대로 행동할 때 부딪히는 장애")
    conflict_with_people: list[ConflictWithPerson]
    abilities: list[str] = Field(description="특수 능력. 명석한 두뇌, 손재주 같은 것도 포함")
    gimmick: str = Field(description="기믹. 작품의 상징 코드와 엮이면 좋다")
    social_relations: str = Field(description="사회관계의 특징")
    webnovel: WebnovelPoints
    why: str = Field(description="이렇게 설계한 근거 (셀링포인트·로그라인과의 연결)")


class Relation(BaseModel):
    a: str
    b: str
    kind: Literal["갈등", "연대", "애정", "이용", "복합"]
    note: str = Field(description="관계 한 줄")


class CastPlan(BaseModel):
    protagonist: CharacterSheet
    antagonists: list[CharacterSheet] = Field(
        description="반동인물 2안: 하나는 주인공 세계관과 정반대인 '대립형', 하나는 같은 결핍에서 다른 선택을 한 '거울형'")
    supporting: list[CharacterSheet] = Field(description="핵심 조연 1~2명")
    relations: list[Relation] = Field(description="인물×인물 관계표")


# ---------------------------------------------------------------- 4. 시놉시스

class Synopsis(BaseModel):
    gi: str = Field(description="기: 주인공이 누구고, 어떤 상태이고, 앞으로 무엇을 할지")
    seung: str = Field(description="승: 여러 사건을 통한 성장의 반복, 위기가 드러남")
    jeon: str = Field(description="전: 위기가 닥치고 메인 갈등이 최고조")
    gyeol: str = Field(description="결: 모든 갈등을 해결하고 이야기의 목적지에 도달")
    why: str


# ---------------------------------------------------------------- 5. 5막·15단계 장

ActName = Literal["발단", "전개", "위기", "절정", "결말"]
BEAT_NAMES = [
    "오프닝 이미지", "주제 명시", "설정", "기폭제", "토론", "2막 진입", "B스토리",
    "재미와 놀이", "중간점", "악당이 다가오다", "절망의 순간", "영혼의 어두운 밤",
    "3막 진입", "피날레", "마지막 이미지",
]


class Act(BaseModel):
    name: ActName
    summary: str


class Beat(BaseModel):
    name: str = Field(description="15단계 장 이름 중 하나")
    summary: str = Field(description="이 장에서 일어나는 일 한두 줄")
    start_ep: int
    end_ep: int
    antagonist_role: str = Field(default="", description="이 장에서 반동인물이 하는 일 (없으면 빈칸)")


class StoryStructure(BaseModel):
    acts: list[Act] = Field(description="5막. 위기 = 1차 위기 해결 후 표면적 승리, 그리고 2차 위기")
    beats: list[Beat] = Field(description="블레이크 스나이더의 15단계 장 (에필로그 제외)")
    why: str


# ---------------------------------------------------------------- 6. 파트·세부파트·에피소드

class Episode(BaseModel):
    subtitle: str = Field(description="연재 소제목")
    summary: str
    start_ep: int
    end_ep: int


class SubPart(BaseModel):
    title: str
    summary: str = Field(description="스토리 진행의 중단위 한두 줄")
    episodes: list[Episode] = Field(description="보통 에피소드 2개 = 세부파트 1개")


class Part(BaseModel):
    title: str
    summary: str = Field(description="스토리 진행의 대단위 한두 줄")
    beats_covered: list[str] = Field(description="이 파트가 덮는 15단계 장 이름")
    subparts: list[SubPart]


class PartPlan(BaseModel):
    parts: list[Part]
    why: str


# ---------------------------------------------------------------- 7. 초반 6화

Stage = Literal["기", "승", "전", "결"]


class StoryEvent(BaseModel):
    no: int
    summary: str = Field(description="사건(작은 스토리) 한 줄. 세부파트의 기·승·전·결 중 하나를 맡는다")
    role_in_subpart: Stage


class Scene(BaseModel):
    no: int
    event_no: int
    stage: Stage = Field(description="이 장면이 사건의 기승전결 중 어디인지")
    summary: str = Field(description="장면 한 줄 요약, 40자 안팎. 대사나 서술 문장을 쓰지 않는다")


class Chapter(BaseModel):
    ep: int
    scenes: list[Scene] = Field(description="한 화에 장면 2~4개")
    cut_point: str = Field(description="이 화를 끊는 지점과 다음 화를 보게 만드는 이유 한 줄")


class OpeningPlan(BaseModel):
    subpart_title: str
    events: list[StoryEvent] = Field(description="사건 4개")
    chapters: list[Chapter] = Field(description="1~6화")
    why: str


# ---------------------------------------------------------------- 검수 결과

class RuleVerdict(BaseModel):
    rule_id: str
    passed: bool
    severity: Literal["fail", "warn"] = "fail"
    reason: str


class JudgeReport(BaseModel):
    verdicts: list[RuleVerdict]


STAGES: dict[int, dict] = {
    1: {"key": "selling_point", "name": "셀링포인트", "schema": SellingPointOptions, "multi": True, "vs_schema": SellingPointPool},
    2: {"key": "logline", "name": "로그라인·전체 줄거리", "schema": LoglineOptions, "multi": True, "vs_schema": LoglinePool},
    3: {"key": "cast", "name": "인물 설계", "schema": CastPlan, "multi": False},
    4: {"key": "synopsis", "name": "시놉시스", "schema": Synopsis, "multi": False},
    5: {"key": "structure", "name": "5막·15단계 장", "schema": StoryStructure, "multi": False},
    6: {"key": "parts", "name": "파트·에피소드", "schema": PartPlan, "multi": False},
    7: {"key": "opening", "name": "초반 6화", "schema": OpeningPlan, "multi": False},
}


# ---------------------------------------------------------------- 0. 기존 자료 가져오기

class PartialCharacter(BaseModel):
    """작가가 이미 쓴 캐릭터 시트. 작가가 채운 칸만 값이 있고 나머지는 빈칸."""
    name: str
    role_guess: Literal["주인공", "반동인물", "조연", "미정"] = "미정"
    gender: str = ""
    age_outer: str = ""
    appearance: str = ""
    personality: str = ""
    concept_line: str = ""
    backstory: str = ""
    social_relations: str = ""
    notes: str = Field(default="", description="그 밖에 작가가 적어둔 메모")


class SourceFact(BaseModel):
    statement: str = Field(description="원고나 메모에서 확정된 설정 한 줄")
    source: str = Field(description="출처 파일 이름")
    evidence: str = Field(description="근거가 되는 원문 구절 (40자 이내로 짧게 인용)")


class ImportResult(BaseModel):
    title: str
    genre: str
    idea_summary: str = Field(description="작가 자료로부터 정리한 작품 아이디어 요약 (3~5문장)")
    characters: list[PartialCharacter]
    facts: list[SourceFact] = Field(description="이미 정해진 설정들 (빙의 경위, 시대, 장소, 인물 관계 등)")
    open_questions: list[str] = Field(description="자료에서 비어 있어 기획 단계에서 정해야 할 것들")
