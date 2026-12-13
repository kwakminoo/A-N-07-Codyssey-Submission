import argparse
from pathlib import Path
import sys

from avreview.core import assert_codegen_ready, compute_status


def main(argv=None):
    parser = argparse.ArgumentParser(description="Recompute human review status from artifacts and exact-hash records")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        status = compute_status(args.output)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"[Fail] review status: {exc}", file=sys.stderr)
        return 1
    print(f"[{'Pass' if status['passed'] else 'Fail'}] required={status['required']} reviewed={status['reviewed']} pending={','.join(status['pending'])} invalid={','.join(status['invalid'])}")
    return 0 if status["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
