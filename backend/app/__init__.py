"""LiveryTrace package.

Version is read from the ``LT_VERSION`` environment variable so a release can
be bumped without touching source; it falls back to the packaged default.
"""
import os

__version__ = os.environ.get("LT_VERSION") or "1.3.3"
