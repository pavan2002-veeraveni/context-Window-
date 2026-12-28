"""Automated unit & task tests covering Tasks 1-5 (success + failure) and all guardrails."""
from __future__ import annotations

import time
import unittest

from app.core.context import compute_accounting, fit_sliding_window
from app.core.errors import (
    ContextBudgetExceededError,
    InvalidBudgetError,
    OutputValidationError,
    ProviderTimeoutError,
    StepLimitExceededError,
    TransientProviderError,
)
from app.core.guardrails import StepLimiter, call_with_timeout_and_retry, validate_model_output
from app.core.summarizer import deterministic_summarize, fit_with_rolling_summary
from app.core.tasks import (
    run_guardrails_demo,
    run_task1_accounting,
    run_task2_sliding_window,
    run_task3_rolling_summary,
    run_task4_overflow,
    run_task5_quality_delta,
)
from app.core.tokens import DeterministicFakeTokenizer
from app.core.tracer import TraceRecorder, redact_secrets


class TestTask1WindowAccounting(unittest.TestCase):
    def setUp(self) -> None:
        self.tok = DeterministicFakeTokenizer()

    def test_accounting_success_fits(self) -> None:
        res = run_task1_accounting(context_ceiling=500, completion_reserve=100, tokenizer=self.tok)
        acc = res["accounting"]
        self.assertTrue(acc["fits"])
        self.assertEqual(acc["total_reserved_usage"], acc["input_tokens"] + acc["completion_reserve"])
        self.assertEqual(acc["free_tokens"], acc["context_ceiling"] - acc["total_reserved_usage"])
        self.assertGreaterEqual(acc["free_tokens"], 0)

    def test_accounting_failure_invalid_limits(self) -> None:
        with self.assertRaises(InvalidBudgetError):
            compute_accounting("sys", [], context_ceiling=100, completion_reserve=100, tokenizer=self.tok)
        with self.assertRaises(InvalidBudgetError):
            compute_accounting("sys", [], context_ceiling=0, completion_reserve=0, tokenizer=self.tok)
        with self.assertRaises(InvalidBudgetError):
            compute_accounting("sys", [], context_ceiling=100, completion_reserve=-5, tokenizer=self.tok)

    def test_tokenizer_framing_overhead_consistent(self) -> None:
        text = "hello world"
        self.assertEqual(self.tok.count_message({"role": "user", "content": text}), self.tok.count_text(text) + 4)


class TestTask2SlidingWindow(unittest.TestCase):
    def setUp(self) -> None:
        self.tok = DeterministicFakeTokenizer()

    def test_sliding_window_evicts_oldest_and_preserves_system(self) -> None:
        res = run_task2_sliding_window(context_ceiling=180, completion_reserve=60, turn_count=10, tokenizer=self.tok)
        self.assertTrue(res["system_preserved"])
        self.assertGreater(res["evicted_count"], 0)
        self.assertEqual(res["kept_count"] % 2, 0, "Atomic user/assistant pairs must not be split")
        self.assertTrue(res["accounting"]["fits"])
        self.assertLessEqual(res["accounting"]["total_reserved_usage"], 180)

    def test_sliding_window_failure_impossible_budget(self) -> None:
        with self.assertRaises(ContextBudgetExceededError):
            fit_sliding_window("System " * 60, [], context_ceiling=50, completion_reserve=20, tokenizer=self.tok)


class TestTask3RollingSummary(unittest.TestCase):
    def setUp(self) -> None:
        self.tok = DeterministicFakeTokenizer()

    def test_rolling_summary_reinjected_and_bounded(self) -> None:
        res = run_task3_rolling_summary(
            context_ceiling=240, completion_reserve=60, summary_max_tokens=60, tokenizer=self.tok
        )
        self.assertGreater(res["evicted_count"], 0)
        self.assertTrue(res["updated_summary"])
        self.assertLessEqual(self.tok.count_text(res["updated_summary"]), 60)
        self.assertTrue(res["accounting"]["fits"])

    def test_rolling_summary_failure_quarantines_corrupt_output(self) -> None:
        history = [
            {"role": "user", "content": f"Message {i} with extra tokens to trigger eviction."}
            for i in range(15)
        ]
        with self.assertRaises(OutputValidationError):
            fit_with_rolling_summary(
                "System prompt",
                history,
                context_ceiling=120,
                completion_reserve=40,
                tokenizer=self.tok,
                summarizer_fn=lambda _prev, _ev: "Bad [CORRUPT_OUTPUT]",
            )

    def test_rolling_summary_failure_invalid_budget(self) -> None:
        with self.assertRaises(InvalidBudgetError):
            deterministic_summarize("", [{"role": "user", "content": "hi"}], summary_max_tokens=5, tokenizer=self.tok)


class TestTask4Overflow200Turns(unittest.TestCase):
    def setUp(self) -> None:
        self.tok = DeterministicFakeTokenizer()

    def test_200_turns_zero_overflow_errors(self) -> None:
        res = run_task4_overflow(
            total_turns=200, context_ceiling=350, completion_reserve=80, summary_max_tokens=80, tokenizer=self.tok
        )
        self.assertEqual(res["calls_completed"], 200)
        self.assertEqual(res["overflow_errors"], 0)
        self.assertTrue(res["stayed_within_ceiling"])
        self.assertGreater(res["total_evictions"], 0)
        self.assertLessEqual(res["max_observed_usage"], 350)

    def test_overflow_failure_step_limit_enforced(self) -> None:
        with self.assertRaises(StepLimitExceededError):
            run_task4_overflow(total_turns=20, max_steps=5, tokenizer=self.tok)


class TestTask5QualityDelta(unittest.TestCase):
    def setUp(self) -> None:
        self.tok = DeterministicFakeTokenizer()

    def test_quality_delta_summary_outperforms_truncation(self) -> None:
        res = run_task5_quality_delta(
            context_ceiling=260, completion_reserve=60, summary_max_tokens=100, filler_turns=18, tokenizer=self.tok
        )
        self.assertEqual(len(res["per_question"]), 5)
        self.assertGreater(res["summary_aggregate"], res["truncation_aggregate"])
        self.assertGreater(res["aggregate_delta"], 0.0)
        self.assertIn("local-deterministic-simulator-v1", res["benchmark_label"])

    def test_quality_delta_failure_invalid_ceiling(self) -> None:
        with self.assertRaises(InvalidBudgetError):
            run_task5_quality_delta(context_ceiling=50, completion_reserve=60, tokenizer=self.tok)


class TestGuardrailsAndTracing(unittest.TestCase):
    def test_timeout_fires_and_is_traced(self) -> None:
        tracer = TraceRecorder("run-timeout", "test", "deterministic")
        start = time.perf_counter()
        with self.assertRaises(ProviderTimeoutError):
            call_with_timeout_and_retry(
                lambda: time.sleep(1.5),
                operation="slow_op",
                timeout_s=0.05,
                max_retries=1,
                tracer=tracer,
            )
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 0.75, "Timeout must return promptly without waiting for hung thread")
        self.assertEqual(tracer.events[-1].outcome, "timeout")
        self.assertEqual(tracer.events[-1].failure_category, "timeout")

    def test_retry_exponential_backoff_capped(self) -> None:
        tracer = TraceRecorder("run-retry", "test", "deterministic")
        sleeps: list[float] = []
        with self.assertRaises(TransientProviderError):
            call_with_timeout_and_retry(
                lambda: (_ for _ in ()).throw(TransientProviderError("503")),
                operation="flaky_op",
                timeout_s=1.0,
                max_retries=3,
                base_backoff_s=0.1,
                sleep_fn=sleeps.append,
                tracer=tracer,
            )
        self.assertEqual(sleeps, [0.1, 0.2])
        self.assertEqual(len(tracer.events), 3)
        self.assertEqual(tracer.events[-1].outcome, "failed_retries_exhausted")

    def test_output_quarantine_and_secret_redaction(self) -> None:
        tracer = TraceRecorder("run-val", "test", "deterministic")
        with self.assertRaises(OutputValidationError):
            validate_model_output("   ", operation="empty_check", tracer=tracer)
        self.assertEqual(tracer.events[-1].outcome, "quarantined")

        redacted = redact_secrets({
            "authorization": "Bearer " + "sk-" + ("0" * 20),
            "note": "api_key=secret123",
            "header": "Bearer abcdef1234567890",
            "aws": "AKIA" + ("0" * 16),
        })
        self.assertEqual(redacted["authorization"], "[REDACTED]")
        self.assertIn("[REDACTED]", redacted["note"])
        self.assertEqual(redacted["header"], "[REDACTED]")
        self.assertEqual(redacted["aws"], "[REDACTED]")

    def test_guardrails_demo_runner(self) -> None:
        res = run_guardrails_demo(tokenizer=DeterministicFakeTokenizer())
        self.assertIn("step_limit", res["results"])
        self.assertIn("timeout", res["results"])
        self.assertIn("retry", res["results"])
        self.assertIn("budget_rejection", res["results"])
        self.assertIn("output_quarantine", res["results"])


if __name__ == "__main__":
    unittest.main()
