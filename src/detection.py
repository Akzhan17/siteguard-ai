from dataclasses import dataclass

Box = tuple[float, float, float, float]
PERSON = "Person"
HELMET = "Helmet"
VEST = "Safety vest"
NO_HELMET = "No helmet"
NO_VEST = "No safety vest"

LABELS = {
    "person": PERSON,
    "worker": PERSON,
    "hardhat": HELMET,
    "hard hat": HELMET,
    "helmet": HELMET,
    "safety helmet": HELMET,
    "safety vest": VEST,
    "vest": VEST,
    "no hardhat": NO_HELMET,
    "no hard hat": NO_HELMET,
    "no helmet": NO_HELMET,
    "no safety vest": NO_VEST,
    "no vest": NO_VEST,
}


@dataclass(frozen=True)
class Detection:
    label: str
    confidence: float
    box: Box

    @property
    def center(self) -> tuple[float, float]:
        x1, y1, x2, y2 = self.box
        return (x1 + x2) / 2, (y1 + y2) / 2
