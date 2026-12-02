import importlib.util
from pathlib import Path

# Load intake.py directly so the tests don't import the other agents,
# which need API keys and network access at import time.
_path = Path(__file__).resolve().parents[1] / "agents" / "intake.py"
_spec = importlib.util.spec_from_file_location("intake", _path)
intake = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(intake)

FULL = "Plan a wedding for 120 guests in New York City in June 2027 with a total budget of $40,000."


def test_complete_request_needs_no_questions():
    result = intake.check_request(FULL)
    assert result.ready
    assert result.details == {
        "location": "New York City",
        "date": "June 2027",
        "guest_count": 120,
        "budget": 40000,
    }
    assert intake.follow_up_questions(result) == []


def test_vague_request_asks_all_four_questions():
    result = intake.check_request("I want an outdoor wedding with vegetarian food.")
    assert result.missing == ["location", "date", "guest_count", "budget"]
    assert len(intake.follow_up_questions(result)) == 4


def test_asks_only_for_what_is_missing():
    result = intake.check_request("150 guests in Austin next spring")
    assert result.missing == ["budget"]
    assert intake.follow_up_questions(result) == [intake.QUESTIONS["budget"]]


def test_month_is_not_mistaken_for_a_location():
    result = intake.check_request("A wedding in June for 80 guests, budget $30k")
    assert "location" in result.missing
    assert result.details["date"] == "June"


def test_budget_formats():
    assert intake.check_request("budget $25k").details["budget"] == 25000
    assert intake.check_request("budget of 18,500").details["budget"] == 18500
    assert intake.check_request("around 60k total").details["budget"] == 60000


def test_flags_budget_too_low_per_guest():
    result = intake.check_request("200 guests in Chicago in May 2027, budget $10,000")
    assert result.ready
    assert len(result.warnings) == 1
    assert "$50 per guest" in result.warnings[0]


def test_gather_details_asks_then_returns_enriched_request():
    answers = iter(["Boston", "October 2027", "90", "$35,000"])
    asked = []

    def fake_ask(prompt):
        asked.append(prompt)
        return next(answers)

    request = intake.gather_details("Help me plan a rustic wedding.", ask=fake_ask)
    assert len(asked) == 4
    assert "Location: Boston" in request
    assert "Guest count: 90" in request
    assert "Still unknown" not in request


def test_gather_details_confirms_low_budget_before_planning():
    answers = iter(["50", "Cut the list to 40"])
    asked = []

    def fake_ask(prompt):
        asked.append(prompt)
        return next(answers)

    request = intake.gather_details("Wedding in Denver in August 2027 with a $3,000 budget", ask=fake_ask)
    assert asked[0] == intake.QUESTIONS["guest_count"] + "\n> "
    assert asked[1].startswith("Before I plan:")
    assert "Budget note from the user: Cut the list to 40" in request


def test_gather_details_skips_questions_when_complete():
    def fail_ask(prompt):
        raise AssertionError("should not ask when the request is complete")

    assert intake.gather_details(FULL, ask=fail_ask) == FULL


def test_gather_details_labels_assumptions_when_user_skips():
    request = intake.gather_details("Plan my wedding.", ask=lambda prompt: "", max_rounds=1)
    assert "Still unknown: location, date, guest count, budget" in request
    assert "label each one clearly" in request
