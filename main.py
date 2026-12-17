"""Command line entry point: runs the full Excel automation without the dashboard.

    python main.py                                  # balanced strategy, settings.yaml
    python main.py --strategy cost --compare        # cost strategy + comparison of all three
    python main.py --max-distance 200 --no-split
"""
from __future__ import annotations

import argparse
import logging
import sys

from src.allocation_engine import STRATEGIES
from src.pipeline import run
from src.report_generator import write_report
from src.utils import load_config, resolve, setup_logging


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="DepotFlow container pickup allocation")
    p.add_argument("--config", help="path to settings.yaml")
    p.add_argument("--strategy", choices=STRATEGIES, help="allocation strategy for the main result")
    p.add_argument("--compare", action="store_true", help="also run the other strategies for comparison")
    p.add_argument("--max-distance", type=float, help="maximum straight-line distance in km")
    p.add_argument("--no-split", action="store_true", help="do not split a request across depots")
    p.add_argument("--requests", help="pickup requests workbook")
    p.add_argument("--depots", help="depot master workbook")
    p.add_argument("--inventory", help="container inventory workbook")
    p.add_argument("--output-dir", help="where the Excel report is written")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    plog = setup_logging()
    log = logging.getLogger("depotflow.cli")
    config = load_config(args.config)
    if args.strategy:
        config["allocation"]["strategy"] = args.strategy
    if args.max_distance:
        config["allocation"]["max_distance_km"] = args.max_distance
    if args.no_split:
        config["allocation"]["allow_split"] = False

    paths = None
    if args.requests or args.depots or args.inventory:
        if not (args.requests and args.depots and args.inventory):
            log.error("Give all three files: --requests, --depots and --inventory")
            return 2
        paths = {"requests": args.requests, "depots": args.depots, "inventory": args.inventory}

    try:
        result = run(config, paths, strategies=list(STRATEGIES) if args.compare else None)
    except (FileNotFoundError, ValueError) as exc:
        log.error("Stopped: %s", exc)
        return 1

    out = write_report(result, config, plog.records, resolve(args.output_dir or config["output"]["directory"]))
    print()
    print(result.comparison().to_string(index=False))
    print(f"\nReport: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
