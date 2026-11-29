"""Safe display of saved text."""

import re


def plain(text: str) -> str:
    """Show saved text as written, without treating it as Markdown."""
    escaped = re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~$:=&])", r"\\\1", text)
    return escaped.replace("\n", "  \n")
