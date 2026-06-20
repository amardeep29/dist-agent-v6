#!/usr/bin/env python3
"""
Distribution Pipeline — placeholder.

Rewired to handoff-first in a later task.

This agent never computes the waterfall. The previous implementation drove an
inline class-level waterfall computation; that engine has been removed. The
pipeline will be rewritten to start from a pushed, completed distribution
handoff. Until then this module exists only so the package imports and
py_compiles cleanly — it imports no removed cascade functions.
"""

_NOT_IMPLEMENTED_MSG = "pipeline is being rewired to handoff-first intake"


def run_distribution(*args, **kwargs):
    raise NotImplementedError(_NOT_IMPLEMENTED_MSG)


if __name__ == "__main__":
    print(_NOT_IMPLEMENTED_MSG)
