import argparse
from pathlib import Path
import sys

import yaml

from avreview.core import create_queue


def main(argv=None):
    parser = argparse.ArgumentParser(description="Prepare a human review queue without creating approvals")
    parser.add_argument("--arch", type=Path, required=True)
    parser.add_argument("--design", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--spec", type=Path, default=Path("outputs/spec"))
    parser.add_argument("--index", type=Path, default=Path("outputs/index"))
    args = parser.parse_args(argv)
    try:
        policy = yaml.safe_load(args.policy.read_text(encoding="utf-8"))
        status = create_queue(args.arch, args.design, args.model, policy, args.output,
                              requirements_path=args.spec / "requirements.jsonl", index_path=args.index / "chunks.jsonl")
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        print(f"[Fail] review queue: {exc}", file=sys.stderr)
        return 1
    print(f"[Pass] required={status['required']} reviewed={status['reviewed']} pending={len(status['pending'])} invalid={len(status['invalid'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
