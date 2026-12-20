"""Reuse access answers while one member's projections are read together.

A socket delivery (``deliver_changes`` in gravewright/realtime/consumers.py) reads
several projections for the same member after one commit: board layers, tokens,
directories, audio and combat. Each projection resolves that member's membership and
scene access again, which made those lookups most of a delivery's SQL. Inside
``scope()`` an answer computed for a key is reused until the scope ends; outside a
scope nothing is cached, so commands and HTTP requests always resolve access anew.

A scope belongs to the context that opened it (one socket's delivery, a fraction of
a second) and never spans members: keys name the member they answer for. Failures
are not cached, so a denial is checked again by the next projection.
"""

from contextlib import contextmanager
from contextvars import ContextVar

_answers = ContextVar('gravewright_read_scope', default=None)


@contextmanager
def scope():
    """Reuse answers in this context, including synchronous calls it makes.

    A projection that opens its own scope during a delivery joins the open one:
    starting over would resolve the member's access again for every projection.
    """
    if _answers.get() is not None:
        yield
        return
    token = _answers.set({})
    try:
        yield
    finally:
        _answers.reset(token)


def reuse(key, compute):
    """``compute()``, or its earlier result for ``key`` inside the current scope."""
    answers = _answers.get()
    if answers is None:
        return compute()
    if key not in answers:
        answers[key] = compute()
    return answers[key]
