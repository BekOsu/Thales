"""
Trace Logging — LangSmith/Langfuse Integration
===============================================
Full pipeline observability. Every LLM call, agent decision, and
risk check is traced for debugging and performance analysis.

From ai_tech.txt: "Trace logging: LangSmith/Langfuse for full
pipeline observability."
"""

import os

from loguru import logger

from app.config import settings


def setup_tracing():
    """Configure tracing provider. Call once at startup."""
    if not settings.ENABLE_TRACE_LOGGING:
        logger.info("Trace logging disabled")
        return

    if settings.TRACE_PROVIDER == "langsmith":
        _setup_langsmith()
    elif settings.TRACE_PROVIDER == "langfuse":
        _setup_langfuse()
    else:
        logger.warning(f"Unknown trace provider: {settings.TRACE_PROVIDER}")


def _setup_langsmith():
    """Configure LangSmith tracing via environment variables."""
    if not settings.LANGSMITH_API_KEY:
        logger.warning("LANGSMITH_API_KEY not set — tracing disabled")
        return

    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_API_KEY"] = settings.LANGSMITH_API_KEY
    os.environ["LANGCHAIN_PROJECT"] = settings.LANGSMITH_PROJECT

    logger.info(f"LangSmith tracing enabled (project: {settings.LANGSMITH_PROJECT})")


def _setup_langfuse():
    """Configure Langfuse tracing via callback handler."""
    try:
        from langfuse.callback import CallbackHandler
        handler = CallbackHandler()
        logger.info("Langfuse tracing enabled")
        return handler
    except ImportError:
        logger.warning("langfuse not installed — tracing disabled")
        return None