"""Small compatibility entry point; implementation lives in the reusable package.

Example: python main_pipeline.py search --place "Example Copper Mine" \
    --input examples/demo/facilities.csv --output outputs/my-query
"""
from mgc_pipeline.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
