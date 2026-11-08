"""Read source data without executing formulas, macros, archives, or source text."""
from .readers import discover, read_tables

__all__ = ["discover", "read_tables"]
