"""Shared Unicode matching; no automatic translation or entity merging."""
import re
import unicodedata


def normalize(value: object) -> str:
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return " ".join("".join(c if c.isalnum() else " " for c in value).split())


def contains(text: str, term: str) -> bool:
    haystack, needle = normalize(text), normalize(term)
    if not needle:
        return False
    return needle in haystack if re.search(r"[\u3400-\u9fff]", needle) else f" {needle} " in f" {haystack} "


def names(row: dict) -> list[str]:
    aliases = row.get("aliases") or []
    return [row.get("canonical_name") or row.get("name") or "",
            *(aliases if isinstance(aliases, list) else [aliases])]
