"""Akatikito — αυτόνομος βοηθός προγραμματισμού."""

APP_NAME = "Akatikito"
__version__ = "2.6.2"

from . import spawn as _spawn  # noqa: E402

_spawn.install()  # every child process starts windowless, before any tool can spawn one

from .agent import Akatikito  # noqa: E402

__all__ = ["APP_NAME", "__version__", "Akatikito"]
