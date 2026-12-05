"""Simple logging setup. Never log secrets or configuration values."""
import logging


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx logs request URLs; the OpenAI SDK logs FULL request bodies at DEBUG (transcripts,
    # invoice data). Pin them so LOG_LEVEL=DEBUG can never leak customer data or credentials.
    for noisy in ("httpx", "httpcore", "openai", "openai._base_client"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
