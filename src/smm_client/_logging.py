"""Shared client logger. Leave handler configuration to the application."""

import logging

LOGGER = logging.getLogger("smm_client")
LOGGER.addHandler(logging.NullHandler())
