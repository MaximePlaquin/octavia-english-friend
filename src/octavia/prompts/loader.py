"""Loads prompt files shipped in this package, with a content-based version id.

`version` = first 12 hex chars of the file's SHA-256: every prompt edit gets a new version,
which is stored with each LLM call. That's how we can later compare prompt versions.
"""

import hashlib
from dataclasses import dataclass
from functools import cache
from importlib import resources


@dataclass(frozen=True)
class Prompt:
    name: str
    text: str
    version: str


@cache
def load_prompt(name: str) -> Prompt:
    text = (resources.files("octavia.prompts") / f"{name}.md").read_text("utf-8").strip()
    version = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    return Prompt(name=name, text=text, version=version)
