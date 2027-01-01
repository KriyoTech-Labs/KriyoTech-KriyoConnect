from unittest.mock import patch
import pytest
from .payment_providers import get_payment_provider, UnsupportedPaymentProvider


def test_provider_boundary_preserves_existing_order_and_verification_contracts():
    provider = get_payment_provider('razorpay')
    with patch('admin_console.billing.razorpay_request', return_value={'id': 'synthetic-order'}) as request:
        assert provider.request('POST', '/orders', {'amount': 100, 'currency': 'INR'}) == {'id': 'synthetic-order'}
        request.assert_called_once_with('POST', '/orders', {'amount': 100, 'currency': 'INR'})
    with patch('admin_console.billing.verify_checkout_signature', return_value=False) as verify:
        assert provider.verify_checkout('synthetic-order', 'synthetic-payment', 'invalid-signature') is False
        verify.assert_called_once()


def test_unsupported_provider_never_falls_back_to_razorpay():
    with patch('admin_console.billing.razorpay_request') as request:
        for name in ['stripe', 'unknown', 'admin_console.billing']:
            with pytest.raises(UnsupportedPaymentProvider):
                get_payment_provider(name)
        request.assert_not_called()
