"""Standalone Track A command; the shared location CLI remains stable for B/C."""
import argparse
import logging
from pathlib import Path

from ..errors import PipelineError
from ..location.catalog import load_catalog
from ..models import dumps
from .acquisition import acquire, save_acquisition


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="MGC source discovery and acquisition (draft-only)")
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--place", required=True)
    parser.add_argument("--input", nargs="*", type=Path, default=[])
    parser.add_argument("--workspace", type=Path, default=Path("research/sources"))
    parser.add_argument("--output", type=Path, required=True, help="New directory; never overwrite a research run")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--follow-links", action="store_true", help="Fetch bounded, policy-allowed leads from saved catalogue links")
    parser.add_argument("--max-follow", type=int, default=12)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        if args.output.exists():
            raise PipelineError("Output directory exists; select a new run directory")
        result = acquire(load_catalog(args.catalog), args.workspace, place=args.place, inputs=args.input,
                         fetch=args.fetch, refresh=args.refresh, follow_links=args.follow_links, max_follow=args.max_follow)
        print(dumps(save_acquisition(result, args.output)))
        return 0
    except (PipelineError, OSError, ValueError, KeyError, ImportError) as exc:
        logging.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
