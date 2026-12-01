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


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if not BASELINE.is_dir():
        print("Λείπει το bench/baseline — τρέξε πρώτα: python bench/make_baseline.py")
        return 1
    if TARGET.exists():
        shutil.rmtree(TARGET)
    shutil.copytree(BASELINE, TARGET)
    print("Επαναφορά:", TARGET)
    return 0


if __name__ == "__main__":
    sys.exit(main())
