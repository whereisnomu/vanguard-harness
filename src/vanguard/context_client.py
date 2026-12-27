"""Preserve model window discovery while limiting local worker context."""

from .agents import ChatClient
from .intake_workflow import CONTEXT_LIMIT


class BudgetedChatClient(ChatClient):
    def loaded_context(self, *, deadline=None, cancel_event=None):
        discovered = super().loaded_context(deadline=deadline, cancel_event=cancel_event)
        if type(discovered) is int and discovered > 0:
            return min(discovered, CONTEXT_LIMIT)
        return None
