"""Single CLI runner for all five Topic 2 assessment tasks and trace generation.

Usage:
    python -m scripts.run_task --task 1|2|3|4|5|guardrails|all [--save-traces ../traces]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.core.tasks import (
    run_guardrails_demo,
    run_task1_accounting,
    run_task2_sliding_window,
    run_task3_rolling_summary,
    run_task4_overflow,
    run_task5_quality_delta,
)
from app.core.tokens import get_tokenizer


def _save_trace(trace_dict: dict, out_dir: Path, filename: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / filename
    target.write_text(json.dumps(trace_dict, indent=2), encoding="utf-8")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Topic 2 Context Window assessment tasks.")
    parser.add_argument(
        "--task",
        required=True,
        choices=["1", "2", "3", "4", "5", "guardrails", "all"],
        help="Which assessment task to run.",
    )
    parser.add_argument(
        "--tokenizer",
        default="auto",
        choices=["auto", "deterministic", "tiktoken"],
        help="Tokenizer implementation.",
    )
    parser.add_argument(
        "--save-traces",
        default=None,
        help="Optional directory to write structured JSON trace files.",
    )
    args = parser.parse_args()
    tok = get_tokenizer(args.tokenizer)
    trace_dir = Path(args.save_traces) if args.save_traces else None

    tasks_to_run = ["1", "2", "3", "4", "5", "guardrails"] if args.task == "all" else [args.task]
    summary_output: dict = {}

    for t in tasks_to_run:
        if t == "1":
            res = run_task1_accounting(tokenizer=tok)
            summary_output["task1"] = {k: v for k, v in res.items() if k != "trace"}
        elif t == "2":
            res = run_task2_sliding_window(tokenizer=tok)
            summary_output["task2"] = {k: v for k, v in res.items() if k != "trace"}
        elif t == "3":
            res = run_task3_rolling_summary(tokenizer=tok)
            summary_output["task3"] = {k: v for k, v in res.items() if k != "trace"}
        elif t == "4":
            res = run_task4_overflow(tokenizer=tok)
            summary_output["task4"] = {k: v for k, v in res.items() if k != "trace"}
            if trace_dir:
                _save_trace(res["trace"], trace_dir, "task4_overflow_200_turns.json")
        elif t == "5":
            res = run_task5_quality_delta(tokenizer=tok)
            summary_output["task5"] = {k: v for k, v in res.items() if k != "trace"}
            if trace_dir:
                _save_trace(res["trace"], trace_dir, "task5_quality_delta.json")
        elif t == "guardrails":
            res = run_guardrails_demo(tokenizer=tok)
            summary_output["guardrails"] = {k: v for k, v in res.items() if k != "trace"}
            if trace_dir:
                _save_trace(res["trace"], trace_dir, "guardrails_error_paths.json")

    print(json.dumps(summary_output, indent=2))


if __name__ == "__main__":
    main()
