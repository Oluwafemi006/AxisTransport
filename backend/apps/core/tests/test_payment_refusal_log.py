from unittest import mock

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, override_settings

from apps.core import payments


class PaymentRefusalLogTests(SimpleTestCase):
    """Un refus du service de paiement garde sa raison dans le journal du serveur."""

    @override_settings(FEDAPAY_ENVIRONMENT="sandbox", FEDAPAY_SECRET_KEY="sk_TEST_cle_fictive")
    def test_refusal_reason_is_logged_without_secret(self):
        response = mock.Mock(status_code=401, text='{"message":"TEST cle invalide"}')
        with mock.patch.object(payments.requests, "request", return_value=response):
            with self.assertLogs("axis.payments", level="WARNING") as logs:
                with self.assertRaises(ValidationError) as ctx:
                    payments._fedapay_request("POST", "transactions", payload={"amount": 6500})
        self.assertIn("refusé par le service de paiement", str(ctx.exception))
        text = "\n".join(logs.output)
        self.assertIn("HTTP 401", text)
        self.assertIn("TEST cle invalide", text)
        self.assertNotIn("sk_TEST_cle_fictive", text)
