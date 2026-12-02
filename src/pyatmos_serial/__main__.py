"""Thin CLI over the diagnostics API: ``python -m pyatmos_serial``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pyatmos_serial.diagnostics import analyze_capture, compare_sessions, snapshot_session
from pyatmos_serial.diagnostics.iter_frames import iter_frames


def main(argv: list[str] | None = None) -> int:
    """Run the diagnostics CLI.

    Args:
        argv: Argument vector; defaults to ``sys.argv[1:]``.
    """
    parser = argparse.ArgumentParser(prog="pyatmos_serial", description="ATMOSNET capture diagnostics")
    sub = parser.add_subparsers(dest="command", required=True)

    summary = sub.add_parser("summary", help="frame counts and peer summary for one capture")
    summary.add_argument("capture", type=Path)

    peers = sub.add_parser("peers", help="list addresses observed in a capture")
    peers.add_argument("capture", type=Path)

    trace = sub.add_parser("trace", help="print decoded frame traces as JSON lines")
    trace.add_argument("capture", type=Path)
    trace.add_argument("--address", type=lambda value: int(value, 16), default=None)
    trace.add_argument("--limit", type=int, default=50)

    compare = sub.add_parser("compare", help="diff two captures by address and payload prefix")
    compare.add_argument("capture_a", type=Path)
    compare.add_argument("capture_b", type=Path)

    args = parser.parse_args(argv)
    if args.command == "summary":
        _cmd_summary(args.capture)
        return 0
    if args.command == "peers":
        _cmd_peers(args.capture)
        return 0
    if args.command == "trace":
        _cmd_trace(args.capture, address=args.address, limit=args.limit)
        return 0
    if args.command == "compare":
        _cmd_compare(args.capture_a, args.capture_b)
        return 0
    return 1


def _cmd_summary(path: Path) -> None:
    report, stats, _traces, pipeline = analyze_capture(path)
    payload = {
        "capture": str(path),
        "stats": stats.summary(),
        "truncated_tail": len(report.truncated_tail),
        "peers": pipeline.peers.summary(),
        "unknown_payloads": len(pipeline.unknown_payloads),
    }
    print(json.dumps(payload, indent=2))


def _cmd_peers(path: Path) -> None:
    _report, _stats, _traces, pipeline = analyze_capture(path)
    print(json.dumps(pipeline.peers.summary(), indent=2))


def _cmd_trace(path: Path, *, address: int | None, limit: int) -> None:
    _report, _stats, traces, _pipeline = analyze_capture(path)
    count = 0
    for item in traces:
        if address is not None and int(item.address, 16) != address:
            continue
        print(json.dumps(item.as_dict()))
        count += 1
        if count >= limit:
            break


def _cmd_compare(path_a: Path, path_b: Path) -> None:
    snap_a = snapshot_session(iter_frames(path_a))
    snap_b = snapshot_session(iter_frames(path_b))
    print(json.dumps(compare_sessions(snap_a, snap_b).as_dict(), indent=2))


if __name__ == "__main__":
    sys.exit(main())
