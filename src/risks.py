from dataclasses import dataclass
from datetime import date, datetime
from uuid import uuid4

from src.reports import LOCAL_ZONE

PRIORITIES = ("Low", "Moderate", "High", "Critical")
STATUSES = ("Pending", "In progress", "Inspected", "Closed")
ACTIONS = {
    "Working at height": "Verify fall protection and guardrails with the site supervisor.",
    "Lifting operations": "Review the lift plan, access controls and exclusion zone with the lifting supervisor.",
    "Mobile equipment": "Review pedestrian separation and equipment checks with the site team.",
    "Electrical": "Have a qualified person review isolation and access controls.",
    "Excavation": "Have a competent person inspect the excavation and access controls.",
    "PPE": "Confirm PPE requirements and verify availability and use on site.",
    "Other": "Assign a responsible person to verify the hazard and document controls.",
}


def qyzylorda_today() -> date:
    return datetime.now(LOCAL_ZONE).date()


def risk_priority(score: int) -> str:
    if score >= 75:
        return "Critical"
    if score >= 40:
        return "High"
    if score >= 15:
        return "Moderate"
    return "Low"


@dataclass(frozen=True)
class RiskIssue:
    id: str
    description: str
    category: str
    severity: int
    likelihood: int
    exposure: int
    status: str
    due_date: date

    @classmethod
    def create(cls, description, category, severity, likelihood, exposure, status, due_date):
        description = description.strip()
        if not 1 <= len(description) <= 500:
            raise ValueError("Enter a description of 1–500 characters.")
        for rating in (severity, likelihood, exposure):
            if type(rating) is not int or not 1 <= rating <= 5:
                raise ValueError("Severity, likelihood and exposure must each be between 1 and 5.")
        if category not in ACTIONS or status not in STATUSES or type(due_date) is not date:
            raise ValueError("Choose a hazard category, inspection status and due date.")
        return cls(str(uuid4()), description, category, severity, likelihood, exposure, status, due_date)

    @property
    def score(self):
        return self.severity * self.likelihood * self.exposure

    @property
    def priority(self):
        return risk_priority(self.score)

    def overdue(self, today: date) -> bool:
        return self.status in ("Pending", "In progress") and self.due_date < today

    def as_report(self, today: date) -> dict:
        return {
            **vars(self), "due_date": self.due_date.isoformat(),
            "risk_score": self.score, "priority": self.priority,
            "overdue": self.overdue(today), "corrective_action": ACTIONS[self.category],
        }
