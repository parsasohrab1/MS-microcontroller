"""TinyML MS lesion-presence screening on public MRI (maturity level 5).

Research software study only: offline screening metrics and MCU size/latency
budgets. Not a medical device; no implant, closed-loop, or clinical deployment
claims.
"""

__all__ = ["run_maturity5"]


def run_maturity5(*args, **kwargs):
    from .run import run_maturity5 as _run

    return _run(*args, **kwargs)
