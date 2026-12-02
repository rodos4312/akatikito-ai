"""Επαναφέρει το έργο του benchmark (D:\\AKATIKITO FAKELOS ERGON2\\bench-tenda) στο αντίγραφο αναφοράς.

Τρέχει πριν από ΚΑΘΕ δοκιμή, ώστε όλες οι μετρήσεις να ξεκινούν από τον ίδιο κώδικα.
Χρήση: python bench/reset.py
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

BASELINE = Path(__file__).resolve().parent / "baseline"
TARGET = Path(r"D:\AKATIKITO FAKELOS ERGON2\bench-tenda")


def reset_target(baseline: Path = BASELINE, target: Path = TARGET) -> Path:
    if not baseline.is_dir():
        raise FileNotFoundError("Λείπει το bench/baseline — τρέξε πρώτα: python bench/make_baseline.py")
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(baseline, target)
    return target


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        dest = reset_target()
    except FileNotFoundError as exc:
        print(str(exc))
        return 1
    print("Επαναφορά:", dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
