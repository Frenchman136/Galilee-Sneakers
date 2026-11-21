import hashlib
import hmac
import json
import secrets

from django.conf import settings
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from orders.models import Payment

from .providers import mock_allowed
from .services import handle_payment_event


def sign(body: bytes) -> str:
    return hmac.new(settings.PAYMENT_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()


@csrf_exempt
@require_POST
def webhook(request, provider):
    """The provider calls this when a payment succeeds or fails.

    Expected JSON: {"event_id": "...", "reference": "...", "status": "success"|"failed", "amount": 12345}
    with an X-Signature header = HMAC-SHA256 of the raw body using PAYMENT_WEBHOOK_SECRET.
    Real gateways each have their own signature scheme and payload: adapt this view when you connect one.
    """
    signature = request.headers.get("X-Signature", "")
    if not hmac.compare_digest(signature, sign(request.body)):
        return HttpResponse(status=400)
    try:
        data = json.loads(request.body)
        event_id, reference, status, amount = data["event_id"], data["reference"], data["status"], int(data["amount"])
    except (ValueError, KeyError, TypeError):
        return HttpResponse(status=400)
    result = handle_payment_event(provider, str(event_id), reference, status, amount)
    return JsonResponse({"result": result})


@require_POST
def mock_outcome(request, reference, outcome):
    """Development only: pretend the customer approved or declined the prompt on their phone."""
    if not mock_allowed():
        raise Http404()
    payment = get_object_or_404(Payment, provider="mock", reference=reference)
    status = "success" if outcome == "approve" else "failed"
    handle_payment_event("mock", f"mock-{reference}-{outcome}-{secrets.token_hex(4)}", reference, status, payment.amount)
    order = payment.order
    return redirect(reverse("orders:pay", args=[order.country.code_lower, order.tracking_token]))
