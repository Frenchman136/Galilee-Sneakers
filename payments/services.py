"""Starting a payment and handling the provider's confirmation (section 19: safe payment handling)."""
from django.db import IntegrityError, transaction

from core.models import MOBILE_MONEY_METHODS
from orders.models import Order, Payment, ProcessedWebhook
from orders.services import OrderError, set_order_status

from .providers import get_provider


def start_payment(order, phone):
    """Ask the provider to prompt the customer's phone for what is due now. Returns the Payment row."""
    provider = get_provider()
    method = order.payment_method
    if method not in MOBILE_MONEY_METHODS:  # cash-on-delivery deposit: the provider detects the network
        method = next((m for m in order.country.payment_method_keys if m in MOBILE_MONEY_METHODS), "mtn_momo")
    result = provider.start_mobile_money(order, order.amount_due_now, phone, method)
    return Payment.objects.create(
        order=order, provider=provider.name, method=method, reference=result.reference,
        amount=order.amount_due_now, phone=phone, raw_response=result.raw,
    )


def handle_payment_event(provider, event_id, reference, status, amount):
    """Apply a confirmation from the provider. Safe to call twice with the same event.

    status: "success" or "failed". Returns a short word describing what happened.
    """
    try:
        with transaction.atomic():
            ProcessedWebhook.objects.create(provider=provider, event_id=event_id)
    except IntegrityError:
        return "duplicate"  # the provider repeated itself; nothing more to do

    with transaction.atomic():
        payment = Payment.objects.select_for_update().filter(provider=provider, reference=reference).first()
        if payment is None:
            return "unknown_payment"
        order = Order.objects.select_for_update().get(pk=payment.order_id)
        if payment.status == Payment.SUCCEEDED:
            return "already_paid"  # same payment, different event id: never deduct stock twice

        if status != "success":
            payment.status = Payment.FAILED
            payment.save(update_fields=["status", "updated_at"])
            if order.payment_status != Order.PAYMENT_PAID:
                order.payment_status = Order.FAILED
                order.save(update_fields=["payment_status", "updated_at"])
            return "failed"

        if int(amount) != payment.amount:
            order.needs_review = True
            order.review_reason = f"Payment of {amount} received but {payment.amount} was expected."
            order.save(update_fields=["needs_review", "review_reason", "updated_at"])
            return "amount_mismatch"

        payment.status = Payment.SUCCEEDED
        payment.save(update_fields=["status", "updated_at"])
        order.payment_status = Order.PARTIAL if order.is_cod else Order.PAYMENT_PAID
        order.save(update_fields=["payment_status", "updated_at"])
        try:
            if order.status == Order.PENDING:
                set_order_status(order, Order.CONFIRMED, note="Payment received")
            if not order.is_cod and order.status == Order.CONFIRMED:
                set_order_status(order, Order.PAID, note="Payment received")
        except OrderError as exc:
            # e.g. the last pair sold while the customer was paying. Keep the money record, flag for a human.
            order.needs_review = True
            order.review_reason = f"Paid, but could not confirm: {exc}"[:200]
            order.save(update_fields=["needs_review", "review_reason", "updated_at"])
            return "paid_needs_review"
        return "paid"
