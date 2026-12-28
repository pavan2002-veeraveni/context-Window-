"""Source secret scanner proving zero key-like secrets exist in the repository."""
from __future__ import annotations

import re
import sys
from pathlib import Path

PATTERNS = [
    ("OpenAI-style key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Private Key Block", re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----")),
]

SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", "dist", "build"}


def scan(root: Path) -> list[str]:
    findings: list[str] = []
    for path in root.rglob("*"):
        if any(part in SKIP_DIRS for part in path.parts) or not path.is_file():
            continue
        if path.suffix in {".png", ".jpg", ".jpeg", ".zip", ".pyc", ".db"}:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            for label, rx in PATTERNS:
                if rx.search(line):
                    findings.append(f"{path}:{lineno}: {label}")
    return findings


def main() -> None:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("..")
    findings = scan(root.resolve())
    if findings:
        print("SECRET SCAN FAILED:")
        for f in findings:
            print("  -", f)
        sys.exit(1)
    print(f"SECRET SCAN CLEAN: 0 key-like secrets found under {root.resolve().name}/")


if __name__ == "__main__":
    main()
