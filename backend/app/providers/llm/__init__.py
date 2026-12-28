from __future__ import annotations

import logging

from app.config import Settings
from app.providers.llm.base import LLMProvider, PassageForExplanation, ProviderError
from app.providers.llm.local import LocalRuleProvider

log = logging.getLogger(__name__)

__all__ = ["LLMProvider", "PassageForExplanation", "ProviderError", "LocalRuleProvider", "get_llm_provider"]


def get_llm_provider(settings: Settings) -> LLMProvider:
    if settings.anthropic_configured:
        try:
            from app.providers.llm.anthropic_provider import AnthropicProvider

            return AnthropicProvider(settings.anthropic_api_key or "", settings.anthropic_model, settings.llm_timeout_s)
        except ProviderError as e:
            log.warning("Anthropic provider unavailable (%s); using local rules", e)
    return LocalRuleProvider()
