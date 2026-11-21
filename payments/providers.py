"""Payment providers.

Only the "mock" provider is built in: it lets you click through a pretend Mobile Money approval while you develop.
To take real money, add a class below for your gateway (Pesapal, Flutterwave, DPO, or a direct MTN MoMo /
Airtel / M-Pesa API), then:
  1. start_mobile_money() asks the gateway to send a payment prompt to the customer's phone and returns its reference;
  2. point the gateway's webhook ("IPN") at /payments/webhook/<provider>/ and make payments.views.webhook verify
     that gateway's signature and map its payload to  (event_id, reference, status, amount);
  3. set PAYMENT_PROVIDER=<provider> in .env.
Check each gateway's current Uganda and Kenya coverage and fees before choosing.
"""
import secrets
from dataclasses import dataclass, field

from django.conf import settings


@dataclass
class ProviderResult:
    reference: str
    status: str = "pending"
    raw: dict = field(default_factory=dict)


class BaseProvider:
    name = "base"

    def start_mobile_money(self, order, amount, phone, method):
        raise NotImplementedError


class MockProvider(BaseProvider):
    name = "mock"

    def start_mobile_money(self, order, amount, phone, method):
        return ProviderResult(reference=f"MOCK-{secrets.token_hex(6).upper()}", raw={"note": "simulated"})


PROVIDERS = {"mock": MockProvider}


def get_provider():
    try:
        return PROVIDERS[settings.PAYMENT_PROVIDER]()
    except KeyError:
        raise RuntimeError(f"Unknown PAYMENT_PROVIDER '{settings.PAYMENT_PROVIDER}'. Add it to payments/providers.py.")


def mock_allowed():
    return settings.PAYMENT_PROVIDER == "mock" and getattr(settings, "ALLOW_MOCK_PAYMENTS", settings.DEBUG)


def online_payments_available():
    """False when the site would otherwise offer Mobile Money that nobody can actually pay."""
    return settings.PAYMENT_PROVIDER != "mock" or mock_allowed()
