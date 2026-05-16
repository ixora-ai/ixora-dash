"""
Accuracy Cases
==============

Agent returns correct data and meaningful insights against DASHDATA on
IBM i. Expected values come from the deterministic seed=42 dataset loaded
by scripts/load_ibmi_data.py and verified live via the `ibmi` CLI.

Eval type: AccuracyEval (1-10 score, pass threshold 7)
"""

CASES: list[dict] = [
    {
        "input": "What plans are available?",
        "expected_output": "Four plans: starter, professional, business, enterprise",
        "guidelines": "Response should mention all four plan tiers by name.",
    },
    {
        "input": "What's our current MRR?",
        # SELECT SUM(MRR) FROM DASHDATA.SUBSCRIPTIONS WHERE STATUS='active'
        "expected_output": "Total MRR around $254,288 (sum of MRR over active subscriptions in DASHDATA.SUBSCRIPTIONS)",
        "guidelines": (
            "Must include a specific dollar amount within ~5% of $254,288. "
            "Bonus for trend context, plan breakdown, or noting the calculation "
            "(SUM(MRR) over STATUS='active')."
        ),
    },
    {
        "input": "How many active subscriptions do we have?",
        # SELECT COUNT(*) FROM DASHDATA.SUBSCRIPTIONS WHERE STATUS='active'  → 589
        "expected_output": "589 active subscriptions in DASHDATA.SUBSCRIPTIONS",
        "guidelines": "Must return a number equal to 589 (exact match — deterministic seed=42 data).",
    },
    {
        "input": "Which acquisition source brings the most revenue?",
        # referral=$70,103.86 > partner=$66,885.86 > paid=$60,171.16 > organic=$57,127.06
        "expected_output": (
            "Referral is the top source by active MRR (~$70k), narrowly ahead of "
            "partner (~$67k), paid (~$60k), and organic (~$57k)."
        ),
        "guidelines": (
            "Must name 'referral' as the top source. Bonus for revenue figures "
            "or a ranked comparison across all four sources."
        ),
    },
    {
        "input": "What's the average satisfaction score for support tickets?",
        # AVG over 407 rated tickets = 3.11 (out of 5). 286 of 693 tickets are NULL/unrated.
        "expected_output": (
            "Average CSAT around 3.1 (out of 5) over rated DASHDATA.SUPPORT_TICKETS; "
            "roughly 286 of 693 tickets (~41%) are unrated (SATISFACTION_SCORE IS NULL)."
        ),
        "guidelines": (
            "Must provide a numeric average close to 3.1. Should mention that a "
            "large share of tickets are unrated (NULL SATISFACTION_SCORE)."
        ),
    },
    {
        "input": "How many customers signed up in 2024?",
        # SELECT COUNT(*) FROM DASHDATA.CUSTOMERS WHERE YEAR(SIGNUP_DATE)=2024  → 315
        "expected_output": "315 customers signed up in 2024 (YEAR(SIGNUP_DATE)=2024 in DASHDATA.CUSTOMERS)",
        "guidelines": "Must return 315 (exact match — deterministic seed=42 data).",
    },
    {
        "input": "What are the top reasons customers cancel?",
        # no_longer_needed=61, budget_cuts=52, missing_features=51, poor_support=50, too_expensive=46, switched_competitor=39
        "expected_output": (
            "Top cancellation reasons from DASHDATA.SUBSCRIPTIONS.CANCELLATION_REASON: "
            "no_longer_needed (~61), budget_cuts (~52), missing_features (~51), "
            "poor_support (~50), too_expensive (~46), switched_competitor (~39)."
        ),
        "guidelines": (
            "Must list specific cancellation reasons from the CANCELLATION_REASON column "
            "with counts. 'no_longer_needed' should be at or near the top."
        ),
    },
]
