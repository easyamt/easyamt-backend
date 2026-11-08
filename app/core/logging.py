"""Enable application metadata logs without enabling verbose SDK/HTTP logging."""
import logging


def configure_logging(level: str) -> None:
    logger = logging.getLogger('app')
    logger.setLevel(level.upper())
    if not logger.hasHandlers():
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter('%(levelname)s %(name)s %(message)s'))
        logger.addHandler(handler)
