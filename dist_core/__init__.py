"""
dist_core — Pinned, deterministic math library for the Distribution Agent.

Covers the distribution pipeline (per-LP bifurcation, JE generation,
verification). This agent never computes the waterfall — it consumes a
completed handoff.

All arithmetic uses Decimal with ROUND_HALF_UP and precision 28.
Functions are called by the thin wrappers each skill writes;
the wrappers are hashed and logged to the audit trail.
"""

__version__ = "1.0.0"
__all__ = [
    "bifurcation", "journal", "verify", "audit",
    "intake", "validation", "notice", "approval", "payment",
    "reconcile", "close",
]

from decimal import Decimal, ROUND_HALF_UP, getcontext

getcontext().prec = 28
ZERO = Decimal("0")
ONE = Decimal("1")
TOLERANCE = Decimal("1.00")
TOLERANCE_STRICT = Decimal("0.01")


def to_d(val):
    """Convert any value to Decimal safely."""
    if isinstance(val, Decimal):
        return val
    if val is None:
        return ZERO
    return Decimal(str(val))


def round_2(val):
    """Round to 2 decimal places using ROUND_HALF_UP."""
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def code_ref(module_name, func_name):
    """Return a versioned code reference for audit logging."""
    return f"dist_core.{module_name}.{func_name}@{__version__}"
