from collections import Counter
from dataclasses import dataclass

from src.detection import HELMET, NO_HELMET, NO_VEST, PERSON, VEST, Detection
from src.ppe_association import DEFAULT_MATCH_CONFIG, MatchConfig, associate

COMPLIANT = "Compliant"
MISSING_HELMET = "Missing helmet"
MISSING_VEST = "Missing safety vest"
MISSING_BOTH = "Missing both"
REVIEW = "Needs manual review"
STATUSES = (COMPLIANT, MISSING_HELMET, MISSING_VEST, MISSING_BOTH, REVIEW)
COLORS = {
    COMPLIANT: "#08795a",
    MISSING_HELMET: "#b42f31",
    MISSING_VEST: "#b42f31",
    MISSING_BOTH: "#9e263c",
    REVIEW: "#a45109",
}


@dataclass(frozen=True)
class Worker:
    worker_id: int
    person: Detection
    status: str
    helmet: str
    vest: str
    reason: str
    evidence: dict[str, Detection]


def _assess(matches, ambiguous, positive, negative, observable, quality_ok, config):
    if positive in ambiguous or negative in ambiguous or positive in matches and negative in matches:
        return "Uncertain", f"{positive} evidence overlaps workers or conflicts."
    if positive in matches:
        return "Detected", ""
    if not quality_ok:
        return "Uncertain", f"Image quality limits the {positive.lower()} assessment."
    if not observable:
        return "Uncertain", f"The {positive.lower()} region is small or touches the frame edge."
    if negative in matches and matches[negative].confidence >= config.negative_confidence:
        return "Potentially missing", ""
    return "Uncertain", f"No clear {positive.lower()} evidence."


def assess_workers(
    detections: list[Detection], size: tuple[int, int], quality_ok: bool = True,
    config: MatchConfig = DEFAULT_MATCH_CONFIG,
) -> list[Worker]:
    people = sorted((item for item in detections if item.label == PERSON), key=lambda item: item.box[:2])
    items = [item for item in detections if item.label in (HELMET, VEST, NO_HELMET, NO_VEST)]
    matches, ambiguous = associate(people, items, config)
    workers = []
    width, _ = size
    for index, (person, evidence, uncertain) in enumerate(zip(people, matches, ambiguous), start=1):
        x1, y1, x2, y2 = person.box
        margin = config.frame_edge_margin
        visible = (x2 - x1 >= config.min_person_width and y2 - y1 >= config.min_person_height
                   and x1 > margin and x2 < width - margin)
        helmet, head_reason = _assess(evidence, uncertain, HELMET, NO_HELMET,
                                      visible and y1 > margin, quality_ok, config)
        vest, torso_reason = _assess(evidence, uncertain, VEST, NO_VEST, visible, quality_ok, config)
        # A supported potential violation is surfaced even if the other item is unresolved.
        missing = (helmet == "Potentially missing", vest == "Potentially missing")
        status = {(True, False): MISSING_HELMET, (False, True): MISSING_VEST, (True, True): MISSING_BOTH}.get(missing)
        status = status or (COMPLIANT if helmet == vest == "Detected" else REVIEW)
        reason = " ".join(filter(None, (head_reason, torso_reason)))
        workers.append(Worker(index, person, status, helmet, vest, reason, evidence))
    return workers


def summarize(detections: list[Detection], workers: list[Worker]) -> dict:
    detected = Counter(item.label for item in detections)
    status_counts = Counter(worker.status for worker in workers)
    violations = sum(status_counts[status] for status in (MISSING_HELMET, MISSING_VEST, MISSING_BOTH))
    unresolved = sum("Uncertain" in (worker.helmet, worker.vest) for worker in workers)
    compliant = status_counts[COMPLIANT]
    return {
        "people": len(workers),
        "helmets": detected[HELMET],
        "vests": detected[VEST],
        "compliant": compliant,
        "violations": violations,
        "review": status_counts[REVIEW],
        "unresolved": unresolved,
        "compliance_ratio": compliant / len(workers) if workers else None,
        "overall_status": "Potential violations" if violations else REVIEW if unresolved or not workers else COMPLIANT,
        "distribution": {status: status_counts[status] for status in STATUSES},
    }
