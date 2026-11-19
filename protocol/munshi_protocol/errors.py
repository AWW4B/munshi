"""Errors shared by the cloud and the shop computer's POS agent.

They live in the protocol package because both sides depend on it and neither depends on the other: the shared cloud
server is installed without the shop-side agent package, and must still be able to name these errors.
"""

from __future__ import annotations


class AgentUnavailable(Exception):
    """There is no readable POS database to answer from: none chosen yet, the file has gone, or this is the cloud."""


class AgentError(Exception):
    """A question the POS database cannot answer, with a code the screens can act on and a message for the owner."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message
