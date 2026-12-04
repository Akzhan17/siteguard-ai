from dataclasses import dataclass
from math import hypot

from src.detection import HELMET, NO_HELMET, NO_VEST, VEST, Box, Detection


@dataclass(frozen=True)
class MatchConfig:
    head_x_inset: float = -0.13
    head_top: float = -0.20
    head_bottom: float = 0.35
    torso_x_inset: float = 0.03
    torso_top: float = 0.16
    torso_bottom: float = 0.73
    min_coverage: float = 0.45
    ambiguity_margin: float = 0.12
    min_person_width: int = 20
    min_person_height: int = 48
    negative_confidence: float = 0.50
    frame_edge_margin: int = 3


DEFAULT_MATCH_CONFIG = MatchConfig()


def _region(box: Box, label: str, config: MatchConfig) -> Box:
    x1, y1, x2, y2 = box
    width, height = x2 - x1, y2 - y1
    if label in (HELMET, NO_HELMET):
        inset, top, bottom = config.head_x_inset, config.head_top, config.head_bottom
    else:
        inset, top, bottom = config.torso_x_inset, config.torso_top, config.torso_bottom
    return x1 + width * inset, y1 + height * top, x2 - width * inset, y1 + height * bottom


def _score(item: Detection, region: Box, min_coverage: float) -> float | None:
    x1, y1, x2, y2 = item.box
    left, top, right, bottom = region
    center_x, center_y = item.center
    if not (left <= center_x <= right and top <= center_y <= bottom):
        return None
    overlap = max(0.0, min(x2, right) - max(x1, left)) * max(0.0, min(y2, bottom) - max(y1, top))
    coverage = overlap / ((x2 - x1) * (y2 - y1))
    if coverage < min_coverage:
        return None
    distance = hypot(
        (center_x - (left + right) / 2) / (right - left),
        (center_y - (top + bottom) / 2) / (bottom - top),
    )
    return 0.55 * coverage + 0.45 * (1 - distance)


def associate(people: list[Detection], items: list[Detection], config: MatchConfig):
    """Each detection can belong to one worker. Close scores remain unresolved."""
    matches: list[dict[str, Detection]] = [{} for _ in people]
    ambiguous: list[set[str]] = [set() for _ in people]
    for item in items:
        candidates = []
        for index, worker in enumerate(people):
            score = _score(item, _region(worker.box, item.label, config), config.min_coverage)
            if score is not None:
                candidates.append((score, index))
        if not candidates:
            continue
        candidates.sort(reverse=True)
        best_score, best_index = candidates[0]
        near = [index for score, index in candidates if best_score - score < config.ambiguity_margin]
        if len(near) > 1:
            for index in near:
                ambiguous[index].add(item.label)
            continue
        previous = matches[best_index].get(item.label)
        if previous is None or item.confidence > previous.confidence:
            matches[best_index][item.label] = item
    return matches, ambiguous
