"""Evaluation of every finished run: how Relay handled the procedure, never the person."""

from relay.evaluation.checks import EVALUATOR_VERSION, evaluate_run
from relay.evaluation.service import RunEvaluator

__all__ = ["EVALUATOR_VERSION", "RunEvaluator", "evaluate_run"]
