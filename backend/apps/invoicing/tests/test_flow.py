"""Facture normalisée à la demande (IFU) : DGI simulée, aucun appel réseau, aucun vrai code."""
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.core.models import Booking, PaymentMethod, User
from apps.core.tests.factories import build_operational_context
from apps.invoicing import client
from apps.invoicing.models import InvoiceRequest, NormalizedInvoice

SELL = "/api/v1/staff/sales/sell/"
TEST_IFU = "0000000000001"  # valeur TEST (13 chiffres)
ACTIVE = dict(
    EMECEF_ENABLED=True, EMECEF_ALLOW_PRODUCTION=False, EMECEF_BASE_URL="https://developper.impots.bj/sygmef-emcf/api",
    EMECEF_TOKEN="TEST-jeton-fictif", EMECEF_IFU="TEST000000009", EMECEF_TAX_GROUP="E",
)
SECURITY = {"dateTime": "11/12/2026 10:00:00", "qrCode": "F;TEST;CODE", "codeMECeFDGI": "TEST-TEST-TEST-TEST-TEST-TEST",
            "counters": "1/1 FV", "nim": "TS01000001"}


@override_settings(**ACTIVE)
class NormalizedInvoiceFlowTests(APITestCase):
    def setUp(self):
        self.ctx = build_operational_context()
        self.counter = User.objects.create_user(username="guichet-emecef-test", password="TEST-x", role=User.Role.COUNTER)
        self.cash = PaymentMethod.objects.create(code="especes-test", label="Espèces TEST", active=True)
        self.client.force_authenticate(self.counter)
        self.n = 0

    def sell(self, **extra):
        self.n += 1
        seat = self.ctx["trip"].seats.order_by("number")[self.n - 1]
        body = {"idempotency_key": f"test-emecef-{self.n:04d}", "payment_method": self.cash.pk, "trip": self.ctx["trip"].pk,
                "seat": seat.pk, "passenger_name": "TEST Passager", "passenger_phone": "0190000099", **extra}
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(SELL, body, format="json")

    def dgi(self, total=None, confirm=None):
        """Simule l'e-MCF : POST (totaux) puis PUT confirm/cancel."""
        def fake(method, url, json=None, headers=None, timeout=None):
            answer = mock.Mock(status_code=200)
            if method == "POST":
                amount = json["items"][0]["price"]
                answer.json.return_value = {"uid": "00000000-0000-0000-0000-00000000TEST", "total": amount if total is None else total}
            elif url.endswith("/confirm"):
                answer.json.return_value = confirm or SECURITY
            else:
                answer.json.return_value = {"dateTime": "", "qrCode": "", "codeMECeFDGI": "", "counters": "", "nim": ""}
            return answer
        return mock.patch.object(client.requests, "request", side_effect=fake)

    def test_without_ifu_no_invoice_and_no_call(self):
        with mock.patch.object(client.requests, "request") as sent:
            response = self.sell()
        self.assertEqual(response.status_code, 201, response.data)
        sent.assert_not_called()
        self.assertFalse(NormalizedInvoice.objects.exists())
        self.assertIsNone(response.data["booking"]["tickets"][0]["print_info"]["normalized_invoice"])

    def test_invalid_ifu_refuses_the_sale_before_anything_is_held(self):
        response = self.sell(invoice_ifu="12345")
        self.assertEqual(response.status_code, 400)
        self.assertIn("IFU", str(response.data))
        self.assertFalse(Booking.objects.exists())

    def test_with_ifu_the_ticket_is_normalized_with_the_real_payment_and_seller(self):
        with self.dgi() as sent:
            response = self.sell(invoice_ifu=TEST_IFU, invoice_name="TEST Entreprise")
        self.assertEqual(response.status_code, 201, response.data)
        invoice = NormalizedInvoice.objects.get()
        self.assertEqual(invoice.status, NormalizedInvoice.Status.NORMALIZED)
        posted = next(call.kwargs["json"] for call in sent.call_args_list if call.args[0] == "POST")
        self.assertEqual(posted["type"], "FV")
        self.assertEqual(posted["items"][0]["taxGroup"], "E")
        self.assertEqual(posted["items"][0]["quantity"], 1)
        self.assertEqual(posted["payment"][0]["name"], "ESPECES")
        self.assertEqual(posted["client"], {"ifu": TEST_IFU, "name": "TEST Entreprise"})
        self.assertEqual(posted["operator"]["name"], "guichet-emecef-test")
        ticket = invoice.ticket
        self.client.force_authenticate(self.ctx["admin"])
        block = self.client.get(f"/api/v1/tickets/{ticket.pk}/").json()["print_info"]["normalized_invoice"]
        self.assertEqual(block["code_mecef"], SECURITY["codeMECeFDGI"])
        self.assertEqual(block["qr_code"], SECURITY["qrCode"])
        self.assertEqual(block["nim"], "TS01000001")

    def test_total_mismatch_cancels_the_request_and_shows_nothing(self):
        with self.dgi(total=1) as sent:
            self.sell(invoice_ifu=TEST_IFU)
        invoice = NormalizedInvoice.objects.get()
        self.assertEqual(invoice.status, NormalizedInvoice.Status.CANCELLED)
        self.assertTrue(any(call.args[1].endswith("/cancel") for call in sent.call_args_list))
        self.assertFalse(any(call.args[1].endswith("/confirm") for call in sent.call_args_list))
        self.assertEqual(invoice.code_mecef, "")

    def test_dgi_down_the_sale_goes_through_and_the_retry_normalizes_later(self):
        import requests

        with mock.patch.object(client.requests, "request", side_effect=requests.ConnectionError("TEST")):
            response = self.sell(invoice_ifu=TEST_IFU)
        self.assertEqual(response.status_code, 201, response.data)
        invoice = NormalizedInvoice.objects.get()
        self.assertEqual(invoice.status, NormalizedInvoice.Status.PENDING)
        with self.dgi():
            call_command("emecef_relancer", stdout=StringIO())
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, NormalizedInvoice.Status.NORMALIZED)

    def test_never_certified_twice(self):
        with self.dgi():
            self.sell(invoice_ifu=TEST_IFU)
        invoice = NormalizedInvoice.objects.get()
        from apps.invoicing import services

        with mock.patch.object(client.requests, "request") as sent:
            services.normalize(invoice.pk)
            call_command("emecef_relancer", stdout=StringIO())
        sent.assert_not_called()

    def test_lost_confirmation_is_checked_before_any_new_invoice(self):
        with self.dgi():
            self.sell(invoice_ifu=TEST_IFU)
        invoice = NormalizedInvoice.objects.get()
        NormalizedInvoice.objects.filter(pk=invoice.pk).update(status=NormalizedInvoice.Status.SENT, code_mecef="")
        gone = mock.Mock(status_code=200)
        gone.json.return_value = {"errorCode": "20", "errorDesc": "TEST déjà finalisée"}
        from apps.invoicing import services

        with mock.patch.object(client.requests, "request", return_value=gone) as sent:
            services.normalize(invoice.pk)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, NormalizedInvoice.Status.TO_CHECK)
        self.assertEqual([call.args[0] for call in sent.call_args_list], ["GET"])  # aucune nouvelle facture

    @override_settings(EMECEF_ENABLED=False)
    def test_disabled_keeps_the_request_without_calling_the_dgi(self):
        with mock.patch.object(client.requests, "request") as sent:
            self.sell(invoice_ifu=TEST_IFU)
        sent.assert_not_called()
        self.assertEqual(InvoiceRequest.objects.get().ifu, TEST_IFU)
        self.assertEqual(NormalizedInvoice.objects.get().status, NormalizedInvoice.Status.PENDING)
