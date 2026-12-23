"""Assistentes do Stark: voz em tempo real (Gemini Live) e texto (terminal)."""

from __future__ import annotations

from stark.assistants.live_assistant import LiveAssistant
from stark.assistants.observer import AssistantObserver, NullObserver
from stark.assistants.text_assistant import TextAssistant

__all__ = ["AssistantObserver", "LiveAssistant", "NullObserver", "TextAssistant"]
