"""Intake step: check a wedding request for missing details before planning.

The planner works best when it knows four things: where, when, how many guests,
and the total budget. This module finds which of those are missing from the
user's request, asks one follow-up question per missing detail, and flags edge
cases (like a budget that is too low for the guest count) that should be
confirmed before any agent starts researching.

It is plain Python with no API calls, so it is fast, free, and easy to test.
"""
import re
from dataclasses import dataclass, field

MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|"
    "november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
)
SEASONS = "spring|summer|fall|autumn|winter"

QUESTIONS = {
    "location": "Which city or area should the wedding be in?",
    "date": "When is the wedding? A date, month, or season is fine.",
    "guest_count": "About how many guests are you expecting?",
    "budget": "What is your total budget, in dollars?",
}

# Below this many dollars per guest, venue, catering, and rentals rarely fit.
MIN_BUDGET_PER_GUEST = 100
MAX_QUESTIONS = len(QUESTIONS)


@dataclass
class IntakeResult:
    details: dict = field(default_factory=dict)
    missing: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return not self.missing


def _parse_money(text: str):
    """Return the largest dollar amount in the text, e.g. '$40,000' or '40k'."""
    amounts = []
    for number, suffix in re.findall(r"\$\s*([\d,]+(?:\.\d+)?)\s*(k|thousand)?", text, re.I):
        value = float(number.replace(",", ""))
        amounts.append(value * 1000 if suffix else value)
    for number in re.findall(r"\b(\d+(?:\.\d+)?)\s*(?:k|thousand)\b(?!\s*guests?)", text, re.I):
        amounts.append(float(number) * 1000)
    for number in re.findall(r"budget\D{0,15}([\d,]{3,})", text, re.I):
        amounts.append(float(number.replace(",", "")))
    return max(amounts) if amounts else None


def _parse_guests(text: str):
    match = re.search(r"\b(\d{1,4})\s*(?:guests?|people|attendees|persons?)\b", text, re.I)
    return int(match.group(1)) if match else None


def _parse_date(text: str):
    patterns = [
        rf"\b(?:{MONTHS})\b(?:\s+\d{{1,2}}(?!\d))?(?:,?\s+\d{{4}})?",
        rf"\b(?:{SEASONS})\b(?:\s+\d{{4}})?",
        r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b",
        r"\b20\d{2}\b",
        r"\bnext (?:year|month|spring|summer|fall|winter)\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            return match.group(0)
    return None


def _parse_location(text: str):
    match = re.search(r"\b(?:in|at|near|around)\s+([A-Z][\w.'-]*(?:\s+[A-Z][\w.'-]*)*)", text)
    if not match:
        return None
    place = match.group(1)
    # "in June" or "in Spring" is a date, not a place.
    if re.fullmatch(rf"(?:{MONTHS}|{SEASONS})", place, re.I):
        return None
    return place


def budget_warnings(details: dict) -> list:
    """Edge cases worth confirming before any agent starts researching."""
    warnings = []
    guests, budget = details.get("guest_count"), details.get("budget")
    if guests is not None and guests <= 0:
        warnings.append("The guest count should be at least 1.")
    if guests and budget is not None:
        per_guest = budget / guests
        if per_guest < MIN_BUDGET_PER_GUEST:
            warnings.append(
                f"${budget:,.0f} for {guests} guests is about ${per_guest:,.0f} per guest, "
                f"which is below the ${MIN_BUDGET_PER_GUEST} per guest most venues and caterers need. "
                "Should the plan cut the guest list, raise the budget, or look for low-cost options?"
            )
    return warnings


def check_request(text: str) -> IntakeResult:
    """Extract the 4 key details and list what is missing or needs a second look."""
    details = {
        "location": _parse_location(text),
        "date": _parse_date(text),
        "guest_count": _parse_guests(text),
        "budget": _parse_money(text),
    }
    found = {k: v for k, v in details.items() if v is not None}
    return IntakeResult(
        details=found,
        missing=[k for k in QUESTIONS if k not in found],
        warnings=budget_warnings(found),
    )


def parse_answer(key: str, answer: str):
    """Read a short reply to one follow-up question, e.g. "Boston" or "90"."""
    answer = answer.strip()
    if not answer:
        return None
    if key == "guest_count":
        match = re.search(r"\d+", answer.replace(",", ""))
        return int(match.group(0)) if match else None
    if key == "budget":
        money = _parse_money(answer)
        if money is not None:
            return money
        match = re.search(r"\d[\d,]*", answer)
        return float(match.group(0).replace(",", "")) if match else None
    return answer  # location and date: keep the user's own words


def follow_up_questions(result: IntakeResult) -> list:
    """One question per missing detail, in a fixed order, capped at MAX_QUESTIONS."""
    return [QUESTIONS[key] for key in QUESTIONS if key in result.missing][:MAX_QUESTIONS]


LABELS = {"location": "Location", "date": "Date", "guest_count": "Guest count", "budget": "Budget"}


def gather_details(request: str, ask=input, max_rounds: int = 2) -> str:
    """Ask follow-up questions until the request has the 4 key details.

    `ask` is injectable so the loop can be tested without a keyboard. Answers
    are added to the request as labeled lines. After `max_rounds` the planner
    runs anyway and is told which details are still unknown, so it labels its
    assumptions instead of guessing silently.
    """
    details = dict(check_request(request).details)
    for _ in range(max_rounds):
        missing = [key for key in QUESTIONS if key not in details]
        if not missing:
            break
        for key in missing[:MAX_QUESTIONS]:
            answer = ask(f"{QUESTIONS[key]}\n> ")
            value = parse_answer(key, answer)
            if value is not None:
                details[key] = value
                request += f"\n{LABELS[key]}: {answer.strip()}"

    for warning in budget_warnings(details):
        answer = ask(f"Before I plan: {warning}\n> ").strip()
        if answer:
            request += f"\nBudget note from the user: {answer}"

    still_missing = [key for key in QUESTIONS if key not in details]
    if still_missing:
        request += (
            "\nStill unknown: " + ", ".join(LABELS[k].lower() for k in still_missing)
            + ". Make reasonable assumptions and label each one clearly in the plan."
        )
    return request
