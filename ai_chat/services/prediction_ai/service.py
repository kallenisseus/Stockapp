"""Main Prediction AI service flow.

Flow:
1) build context
2) call LLM for decision
3) enforce hard rules
4) store memory
5) render response

If any required step fails, prediction returns a clear failure message instead
of inventing a deterministic recommendation.
"""

import logging

from .context import add_constraints_to_context, build_prediction_context
from .enforce import build_constraint_state, enforce_llm_recommendation, serialize_constraints_for_llm
from .llm import run_prediction_llm_decision
from .render import (
    PREDICTION_FAILED_MESSAGE,
    SIMULATION_DISCLAIMER,
    build_prediction_payload,
    prediction_payload_to_text,
)
from .store import store_llm_prediction_result

logger = logging.getLogger(__name__)


def build_home_prediction_answer(user, companies, target_currency, history=None):
    """Build the homepage prediction response payload."""
    try:
        context = build_prediction_context(user, companies, target_currency)
        constraint_state = build_constraint_state(context)
        llm_context = add_constraints_to_context(context, serialize_constraints_for_llm(constraint_state))

        # LLM decision boundary: this is where recommendation direction is chosen.
        llm = run_prediction_llm_decision(llm_context, history=history or [])

        # Backend boundary: only hard validation and whole-share sizing happen here.
        enforced_plan = enforce_llm_recommendation(llm.get("parsed"), constraint_state)
        stock_memory_by_ticker = store_llm_prediction_result(
            user,
            companies,
            target_currency,
            context=context,
            llm_payload=llm.get("parsed"),
            enforced_plan=enforced_plan,
        )
        response_context = {
            **llm_context,
            "stock_memory_by_ticker": stock_memory_by_ticker,
            "enforced_plan": enforced_plan,
        }
        prediction_payload = build_prediction_payload(enforced_plan=enforced_plan, llm_payload=llm.get("parsed"))
        return {
            "answer": prediction_payload_to_text(prediction_payload),
            "prediction": prediction_payload,
            "context": response_context,
            "disclaimer": SIMULATION_DISCLAIMER,
            "mode": llm.get("mode", "llm"),
            "model": llm.get("model"),
        }
    except Exception as exc:
        logger.warning("Prediction failed; no fallback recommendation was generated: %s", exc)

    return {
        "answer": PREDICTION_FAILED_MESSAGE,
        "prediction": None,
        "context": {},
        "disclaimer": SIMULATION_DISCLAIMER,
        "mode": "failed",
        "model": None,
    }

