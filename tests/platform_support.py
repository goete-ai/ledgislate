"""Declared platform capabilities for tests that need one (20.01).

Some behaviour exists only where the host supports it. Execution capture
(`run`) is implemented for Linux only; elsewhere the product refuses it as
`unsupported_capability`. Some filesystems, such as APFS, refuse non-UTF-8
file names. Tests that need one of these use its decorator. Where the host
lacks the capability they are skipped with the exact declared reason.
`tools/run_platform_row.py` counts such a skip as a declared unsupported
capability only when `host_refusals()`, run by the row's own interpreter,
confirms that this host really refuses it. Any other skip stays an ordinary
nonpassing outcome.
"""

import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from ledgislate.domain.errors import UnsupportedCapability
from ledgislate.execution.process import validate_capture_support

UNSUPPORTED_EXECUTION_CAPTURE = "unsupported capability: execution capture (Linux only)"
UNSUPPORTED_NON_UTF8_NAMES = "unsupported capability: non-UTF-8 file names on this filesystem"


def execution_capture_refusal() -> str | None:
    """The product's own refusal on this host, or None when capture is supported."""
    try:
        validate_capture_support()
    except UnsupportedCapability as refusal:
        return str(refusal)
    return None


def non_utf8_names_refusal() -> str | None:
    """The temporary filesystem's refusal of a non-UTF-8 name, or None if it accepts one."""
    base = tempfile.mkdtemp(prefix="ledgislate names ")
    try:
        os.mkdir(os.fsencode(base) + b"/\xff")
    except OSError as refusal:
        return f"{type(refusal).__name__}: {refusal.strerror}"
    finally:
        shutil.rmtree(os.fsencode(base), ignore_errors=True)
    return None


def host_refusals() -> dict[str, str | None]:
    """Each declared reason and this host's actual refusal (None when supported)."""
    return {UNSUPPORTED_EXECUTION_CAPTURE: execution_capture_refusal(),
            UNSUPPORTED_NON_UTF8_NAMES: non_utf8_names_refusal()}


EXECUTION_CAPTURE = execution_capture_refusal() is None
NON_UTF8_NAMES = non_utf8_names_refusal() is None

requires_execution_capture = unittest.skipUnless(EXECUTION_CAPTURE,
                                                 UNSUPPORTED_EXECUTION_CAPTURE)
requires_non_utf8_names = unittest.skipUnless(NON_UTF8_NAMES, UNSUPPORTED_NON_UTF8_NAMES)
