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
    if re.search(r"[\u3400-\u9fff]", needle):
        return needle in haystack
    if f" {needle} " in f" {haystack} ":
        return True
    # PDF text can drop a space between words ("BoaVista"). Allow a compact match
    # only for multi-word terms made of alphabetic words of 3+ letters.
    words = needle.split()
    return (len(words) > 1 and all(w.isalpha() and len(w) >= 3 for w in words)
            and f" {''.join(words)} " in f" {haystack} ")


def names(row: dict) -> list[str]:
    aliases = row.get("aliases") or []
    return [row.get("canonical_name") or row.get("name") or "",
            *(aliases if isinstance(aliases, list) else [aliases])]
