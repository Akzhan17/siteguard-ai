from src.detection import HELMET, NO_HELMET, NO_VEST, PERSON, VEST, Detection
from src.ppe_association import MatchConfig
from src.safety import COMPLIANT, MISSING_BOTH, MISSING_HELMET, MISSING_VEST, REVIEW, assess_workers


def detection(label, box, confidence=0.9):
    return Detection(label, confidence, box)


PERSON_LEFT = detection(PERSON, (30, 30, 130, 230))
PERSON_RIGHT = detection(PERSON, (170, 30, 270, 230))
HELMET_LEFT = detection(HELMET, (58, 21, 102, 57))
VEST_LEFT = detection(VEST, (47, 90, 112, 153))


def test_cross_worker_ppe_cannot_make_another_worker_compliant():
    vest_right = detection(VEST, (190, 88, 250, 152))
    workers = assess_workers([PERSON_RIGHT, PERSON_LEFT, HELMET_LEFT, vest_right], (330, 250))
    assert [worker.status for worker in workers] == [REVIEW, REVIEW]
    assert list(workers[0].evidence) == [HELMET]
    assert list(workers[1].evidence) == [VEST]


def test_close_scores_leave_overlap_unresolved():
    adjacent = detection(PERSON, (36, 30, 136, 230))
    workers = assess_workers([PERSON_LEFT, adjacent, HELMET_LEFT, VEST_LEFT], (330, 250))
    assert all(worker.status == REVIEW and not worker.evidence for worker in workers)
    assert all("overlaps workers" in worker.reason for worker in workers)


def test_geometry_checks_the_body_region():
    vest_near_feet = detection(VEST, (55, 182, 100, 219))
    workers = assess_workers([PERSON_LEFT, HELMET_LEFT, vest_near_feet], (320, 250))
    assert workers[0].status == REVIEW
    assert VEST not in workers[0].evidence


def test_violation_requires_associated_visible_evidence():
    bare_head = detection(NO_HELMET, (58, 34, 102, 62))
    bare_torso = detection(NO_VEST, (53, 85, 110, 142))
    scenarios = (
        (HELMET_LEFT, VEST_LEFT, COMPLIANT),
        (bare_head, VEST_LEFT, MISSING_HELMET),
        (HELMET_LEFT, bare_torso, MISSING_VEST),
        (bare_head, bare_torso, MISSING_BOTH),
        (HELMET_LEFT, bare_head, REVIEW),
    )
    for first, second, status in scenarios:
        worker = assess_workers([PERSON_LEFT, first, second], (330, 250))[0]
        assert worker.status == status
    assert assess_workers([PERSON_LEFT, bare_head, bare_torso], (330, 250), quality_ok=False)[0].status == REVIEW


def test_low_confidence_and_clipped_head_are_uncertain():
    weak = detection(NO_HELMET, (58, 34, 102, 62), 0.49)
    config = MatchConfig(negative_confidence=0.50)
    assert assess_workers([PERSON_LEFT, weak, VEST_LEFT], (330, 250), config=config)[0].status == REVIEW
    clipped = detection(PERSON, (30, 0, 130, 230))
    bare_head = detection(NO_HELMET, (58, 4, 102, 38))
    assert assess_workers([clipped, bare_head, VEST_LEFT], (330, 250))[0].status == REVIEW
