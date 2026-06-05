"""LLM integration layer - LangChain + DashScope."""

from .model import get_chat_model
from .chains.analysis_chain import build_analysis_chain
from .chains.metric_chain import build_metric_chain
from .chains.trend_chain import build_trend_chain

__all__ = [
    "get_chat_model",
    "build_analysis_chain",
    "build_metric_chain",
    "build_trend_chain",
]
