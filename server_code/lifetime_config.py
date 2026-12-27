"""What lifetime access means in THIS app (Lifetime.py is the same in every app; this file is the app's own).

    APP_NAME   shown on the offer and on the Stripe receipt
    FREE       what everyone gets (shown on the offer, so people see what they keep)
    PAID       what the one-time price unlocks (shown on the offer); keep each line short
    PRICE      the one-time price in US dollars
    CAPS       fair-use limits for lifetime buyers per month, e.g. {"scans": 20} (check with Lifetime.within_cap)
    FREE_CAPS  the same limits for free users, e.g. {"scans": 3}
Written by tools/lifetime_rollout.py from APP_MAKER/money/lifetime/plan.json; edit freely afterwards.
"""
APP_NAME = "Agent Studio"
FREE = [
    "One complete agent: face, voice, sources, topics, public page",
    "Expert approval, check-again dates, versions and rollback",
    "Test questions and what changed before every publish",
    "The record of any single answer, sealed, for visitors and for you",
    "The inbox of unanswered questions, interview mode, pronunciation list",
    "AI label, handover to a person, one run of the trick questions",
    "Coverage report and the audit trail as a CSV",
]
PAID = [
    "As many agents as you need, up to 25",
    "The agent on your own website",
    "A second approver: two people say yes to the same words",
    "A compliance reviewer who can comment and block",
    "A results page for your sponsor, on a private link",
    "Trick questions as often as you like, with the report",
    "Approval report for every version, ready to print",
]
PRICE = 149
CAPS = {}
FREE_CAPS = {}
