"""Explicit provider boundary over the established payment verification service.

New providers must implement this interface and their own verified settlement
adapter. Unknown providers never fall back to another gateway.
"""
from typing import Protocol
from . import billing


class PaymentProvider(Protocol):
    name: str

    def configured(self) -> bool: ...
    def request(self, method: str, path: str, payload=None): ...
    def verify_checkout(self, order_id: str, payment_id: str, signature: str) -> bool: ...
    def verify_webhook(self, raw_body: bytes, signature: str) -> bool: ...


class UnsupportedPaymentProvider(ValueError):
    pass


class RazorpayProvider:
    name = 'razorpay'

    def configured(self):
        return billing.gateway_configured()

    def request(self, method, path, payload=None):
        return billing.razorpay_request(method, path, payload)

    def verify_checkout(self, order_id, payment_id, signature):
        return billing.verify_checkout_signature(order_id, payment_id, signature)

    def verify_webhook(self, raw_body, signature):
        return billing.verify_webhook_signature(raw_body, signature)


def get_payment_provider(name='razorpay') -> PaymentProvider:
    # No dynamic module/class loading from tenant data or environment strings.
    if name == 'razorpay':
        return RazorpayProvider()
    raise UnsupportedPaymentProvider('This payment provider has no verified settlement adapter.')


def gateway_configured():
    return get_payment_provider().configured()


def razorpay_request(method, path, payload=None):
    return get_payment_provider().request(method, path, payload)


def verify_checkout_signature(order_id, payment_id, signature):
    return get_payment_provider().verify_checkout(order_id, payment_id, signature)
