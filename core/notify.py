"""Sends customer and owner messages and keeps a log of them. Never raises: a slow or broken
provider must not break checkout."""
import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.utils.html import escape, linebreaks
from django.utils.module_loading import import_string

from .models import Message

logger = logging.getLogger(__name__)

def _html(body):
    """Simple branded HTML wrapper around the plain-text message."""
    return (
        '<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;color:#111">'
        f'<h2 style="margin:0 0 12px">{escape(settings.SHOP_NAME)}</h2>'
        f'<div style="font-size:15px;line-height:1.5">{linebreaks(escape(body))}</div>'
        '<hr style="border:none;border-top:1px solid #ddd;margin:20px 0">'
        f'<p style="font-size:12px;color:#777">You got this because you ordered from {escape(settings.SHOP_NAME)}.</p>'
        '</div>'
    )

def send_message(channel, to, body, *, subject="", template=""):
    if not to:
        return None
    msg = Message.objects.create(channel=channel, to=to, subject=subject, body=body, template=template)
    try:
        if channel == Message.EMAIL:
            mail = EmailMultiAlternatives(
                subject or settings.SHOP_NAME, body, settings.DEFAULT_FROM_EMAIL, [to],
                reply_to=[settings.REPLY_TO_EMAIL] if settings.REPLY_TO_EMAIL else None,
            )
            mail.attach_alternative(_html(body), "text/html")
            mail.send(fail_silently=False)
            msg.status = "sent"
        else:
            result = import_string(settings.SMS_BACKEND)().send(to, body)
            msg.status = result if isinstance(result, str) else "sent"
    except Exception as exc:  # noqa: BLE001 - logging is the point here
        logger.exception("Could not send %s to %s", channel, to)
        msg.status = "failed"
        msg.error = str(exc)[:200]
    msg.save(update_fields=["status", "error"])
    return msg


def send_to_customer(order, body, *, subject="", template=""):
    """SMS to the phone on the order, plus an email if one was given."""
    send_message(Message.SMS, order.phone, body, template=template)
    if order.email:
        send_message(Message.EMAIL, order.email, body, subject=subject or f"Order {order.reference}", template=template)
