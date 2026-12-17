"""부재 필터와 제목·키워드 가중치로 로컬 문서의 검색 순위를 계산한다."""
import re
from typing import Any

from app.ontology.ontology_engine import COMPONENT_ALIASES, COMPONENT_MAP


_GENERAL_TERMS = {"기록", "이력", "관측", "측정", "비교", "추이"}
_LABELS = {
    label: {name.lower() for name in (label, *COMPONENT_ALIASES[key])}
    for key, label in COMPONENT_MAP.items()
}
_REQUEST_WORDS = re.compile(
    r"(?:같은|해당|위치|부재|이전|최근|전체|과거|기존|최신|관련|대한|대해|지금까지|"
    r"보여|알려|찾아|조회|확인|정리|설명|해줘|주세요|부탁|어떻게|뭐야|목록|내역|정보|데이터)"
)


def _matches_topic(terms: set[str], component: str, topics: list[str]) -> bool:
    """세부 주제를 먼저 대조한다. 일반 요청어만으로 다른 측정의 근거를 고르지 않는다."""
    matched = {topic for topic in topics if any(
        term == topic.lower() or (len(topic) > 1 and term.startswith(topic.lower()))
        for term in terms
    )}
    if not matched:
        return False
    labels = _LABELS[component]
    return all(
        re.sub(r"(?:의|에서|은|는|을|를|에)$", "", term) in labels
        or term.startswith(tuple(_GENERAL_TERMS | matched))
        or term.startswith(("mm", "발견", "나타남", "측정값", "얼마", "밀리", "수치", "몇밀리"))
        or _REQUEST_WORDS.match(term) or term[0].isdigit()
        for term in terms
    )


class RagRetriever:
    def __init__(self, records: list[dict[str, Any]]):
        self.records = records

    def retrieve(
        self,
        question: str,
        component_type: str | None = None,
        category: str | None = None,
        requested_topic: str | None = None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        if top_k < 1:
            return []
        component_label = COMPONENT_MAP.get(component_type)
        if component_label is None and (
            component_type is not None or category == "component_threshold"
        ):
            return []
        query_terms = _expand_query(
            " ".join(item for item in (question, requested_topic) if item)
        )
        candidate_records = [
            record
            for record in self.records
            if _component_matches(record, component_label)
        ]

        if component_label and category == "component_threshold":
            exact_component_records = [
                record
                for record in candidate_records
                if record.get("category") == category
                and _same_component(record.get("component"), component_label)
            ]

            if exact_component_records:
                candidate_records = exact_component_records
            else:
                return []
        elif category:
            category_records = [
                record
                for record in candidate_records
                if record.get("category") == category
            ]

            if category_records:
                candidate_records = category_records

        scored_records: list[tuple[float, dict[str, Any]]] = []
        for record in candidate_records:
            score = self._score_record(record, query_terms, component_label, category)
            if score > 0:
                scored_records.append((score, record))

        scored_records.sort(key=lambda item: (-item[0], item[1]["id"]))
        return [record for _, record in scored_records[:top_k]]

    # 레코드 관련도 점수를 계산하는 함수
    @staticmethod
    def _score_record(
        record: dict[str, Any],
        query_terms: set[str],
        component_label: str | None,
        category: str | None,
    ) -> float:
        record_component = _normalize_component(record.get("component"))
        normalized_component = _normalize_component(component_label)

        if component_label and record_component:
            if record_component != normalized_component:
                return 0

        # 부재명은 검색 범위만 정한다. 주제가 지정된 문서는 주제도 일치해야 한다.
        topics = record.get("keywords", [])
        if component_label and topics and not _matches_topic(query_terms, component_label, topics):
            return 0

        searchable = " ".join(
            [
                record.get("title", ""),
                record.get("category", ""),
                record.get("component", ""),
                record.get("authority", ""),
                record.get("content", ""),
                " ".join(record.get("keywords", [])),
            ]
        ).lower()
        score = 0.0
        title_terms = set(
            re.findall(
                r"[가-힣a-zA-Z]+|\d+(?:\.\d+)?",
                record.get("title", "").lower(),
            )
        )
        keyword_terms = set(
            re.findall(
                r"[가-힣a-zA-Z]+|\d+(?:\.\d+)?",
                " ".join(
                    [
                        record.get("component", ""),
                        " ".join(record.get("keywords", [])),
                    ]
                ).lower(),
            )
        )

        for term in query_terms:
            if term.lower() in searchable:
                score += 1.0 + min(len(term), 8) / 8

            normalized_term = re.sub(r"\s+", "", term.lower())
            for weight, metadata_terms in ((4.0, title_terms), (2.0, keyword_terms)):
                matched = [
                    item
                    for item in metadata_terms
                    if len(item) >= 2 and item in normalized_term
                ]
                if not matched:
                    continue
                normalized_metadata = max(matched, key=len)
                score += weight + min(len(normalized_metadata), 8) / 2

        if component_label and record_component == normalized_component:
            score += 12.0
        if category and record.get("category") == category:
            score += 5.0

        return score


# 질문 검색어를 확장하는 함수
def _expand_query(question: str) -> set[str]:
    terms = set(
        re.findall(r"[가-힣a-zA-Z]+|\d+(?:\.\d+)?", question.lower())
    )
    if terms.intersection({"폭은", "폭이", "폭을"}):
        terms.add("폭")
    return {term for term in terms if len(term) > 1 or term[0].isdigit() or term == "폭"}


# 부재 필터가 맞는지 확인하는 함수
def _component_matches(
    record: dict[str, Any],
    component_label: str | None,
) -> bool:
    if not component_label:
        return True

    record_component = _normalize_component(record.get("component"))
    normalized_component = _normalize_component(component_label)
    return not record_component or record_component == normalized_component


# 두 부재명이 같은지 확인하는 함수
def _same_component(first: str | None, second: str | None) -> bool:
    if not first or not second:
        return False
    return _normalize_component(first) == _normalize_component(second)


# 부재 표기를 온톨로지 명칭으로 정규화하는 함수
def _normalize_component(component: str | None) -> str:
    normalized = re.sub(r"\s+", "", component or "")
    aliases = {
        "콘크리트교각": "교각",
        "교대구체": "교대",
        "철근콘크리트거더": "RC거더",
        "프리스트레스콘크리트거더": "PSC거더",
        "콘크리트바닥판": "RC바닥판",
    }
    return aliases.get(normalized, normalized)
