"""SMS backends. The default one only logs, so nothing is sent (or charged) while you build.

To send real SMS, add a class here that talks to your provider (for example Africa's Talking, Twilio or
Infobip - compare current Uganda + Kenya coverage and price first) and point SMS_BACKEND at it in settings.py.
"""
import logging

logger = logging.getLogger(__name__)


class ConsoleSMS:
    def send(self, to, body):
        logger.info("SMS to %s: %s", to, body)
        return "logged"
