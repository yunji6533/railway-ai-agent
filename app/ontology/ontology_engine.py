"""부재 명칭 사전. 공개판은 실제 시설물 및 판정 기준 없이 동작한다."""
COMPONENT_MAP = {
    "PIER": "교각", "ABUTMENT": "교대", "PSC_GIRDER": "PSC거더",
    "RC_GIRDER": "RC거더", "RC_DECK": "RC바닥판",
}
COMPONENT_ALIASES = {
    "PIER": ("교각", "pier"),
    "ABUTMENT": ("교대", "abutment"),
    "PSC_GIRDER": ("PSC거더", "PSC 거더", "프리스트레스콘크리트거더"),
    "RC_GIRDER": ("RC거더", "RC 거더", "철근콘크리트거더"),
    "RC_DECK": ("바닥판", "deck"),
}
