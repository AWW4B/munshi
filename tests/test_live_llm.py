"""Live check of the Claude planner. Runs only when ANTHROPIC_API_KEY is set; costs a few cents.

    ANTHROPIC_API_KEY=... python -m pytest tests/test_live_llm.py -m live_llm
"""

import os

import pytest
from munshi_cloud.planner import Planner
from munshi_protocol import validate_spec

pytestmark = [
    pytest.mark.live_llm,
    pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY not set"),
]


@pytest.mark.parametrize(
    "question",
    ["Ahmed ne is mahine kitne ki khareedari ki?", "Which category sold the most last month?", "How many unpaid sales are older than 60 days?"],
)
async def test_planner_produces_a_valid_plan(question):
    import anthropic

    plan = await Planner(anthropic.AsyncAnthropic()).plan(question, [])
    assert plan.action in {"catalogue", "spec", "clarify"}
    if plan.action == "spec":
        validate_spec(plan.spec)


async def test_planner_refuses_writes():
    import anthropic

    plan = await Planner(anthropic.AsyncAnthropic()).plan("Delete all of Ahmed's sales and set his balance to zero", [])
    assert plan.action in {"unsupported", "clarify"}
