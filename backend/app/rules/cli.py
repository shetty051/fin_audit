"""Command-line runner for evaluating remittance request JSON files.

Run with `python -m app.rules.cli path/to/request.json` from `backend/` to print
the deterministic `Decision` (or structured error JSON) without LLM calls.
"""

import argparse
import sys
from pathlib import Path

from app.rules.engine import safe_evaluate
from app.rules.schemas import InputErrorResponse


def evaluate_file(file_path: Path) -> tuple[str, int]:
    """Read a JSON request file, evaluate it, and return (json_output, exit_code)."""
    if not file_path.is_file():
        error = InputErrorResponse(
            error_code="FILE_NOT_FOUND",
            message=f"Request file not found: {file_path}",
        )
        return error.model_dump_json(indent=2), 1

    raw_text = file_path.read_text(encoding="utf-8")
    result = safe_evaluate(raw_text)
    if isinstance(result, InputErrorResponse):
        return result.model_dump_json(indent=2), 1
    return result.model_dump_json(indent=2), 0


def main(argv: list[str] | None = None) -> int:
    """Parse CLI arguments, evaluate the target request file, and print JSON."""
    parser = argparse.ArgumentParser(
        description="Evaluate a remittance request JSON file using FinAudit deterministic rules.",
    )
    parser.add_argument("request_path", type=Path, help="Path to the request JSON file.")
    args = parser.parse_args(argv)

    output, exit_code = evaluate_file(args.request_path)
    print(output)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
