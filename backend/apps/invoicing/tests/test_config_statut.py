"""Réglages e-MECeF et commande de vérification : réponses simulées, aucun appel réseau."""
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings

from apps.invoicing import client, config

TEST_URL = "https://developper.impots.bj/sygmef-emcf/api"
PROD_URL = "https://sygmef.impots.bj/emcf/api"
COMPLETE = dict(EMECEF_BASE_URL=TEST_URL, EMECEF_TOKEN="TEST-jeton-fictif", EMECEF_IFU="TEST0000000000", EMECEF_TAX_GROUP="A")


class ConfigTests(SimpleTestCase):
    @override_settings(EMECEF_ENABLED=False, EMECEF_TOKEN="", EMECEF_IFU="", EMECEF_TAX_GROUP="")
    def test_disabled_by_default_and_tax_group_never_guessed(self):
        self.assertFalse(config.active())
        self.assertTrue(any("EMECEF_TAX_GROUP" in text for text in config.problems()))

    @override_settings(EMECEF_ENABLED=True, **{**COMPLETE, "EMECEF_TAX_GROUP": "Z"})
    def test_invalid_tax_group_keeps_invoicing_off(self):
        self.assertFalse(config.active())

    @override_settings(EMECEF_ENABLED=True, EMECEF_ALLOW_PRODUCTION=False, **{**COMPLETE, "EMECEF_BASE_URL": PROD_URL})
    def test_production_server_refused_without_explicit_permission(self):
        self.assertFalse(config.active())
        self.assertFalse(config.can_call_api())
        with mock.patch.object(client.requests, "request") as sent:
            with self.assertRaises(client.EmecefError):
                client.invoice_status()
        sent.assert_not_called()

    @override_settings(EMECEF_ENABLED=True, EMECEF_ALLOW_PRODUCTION=False, **COMPLETE)
    def test_complete_test_settings_are_active(self):
        self.assertEqual(config.problems(), [])
        self.assertTrue(config.active())


@override_settings(EMECEF_ENABLED=False, EMECEF_ALLOW_PRODUCTION=False, **COMPLETE)
class StatusCommandTests(SimpleTestCase):
    def run_command(self, *args):
        out = StringIO()
        call_command("emecef_statut", *args, stdout=out)
        return out.getvalue()

    def test_without_call_nothing_is_sent_and_token_never_printed(self):
        with mock.patch.object(client.requests, "request") as sent:
            text = self.run_command()
        sent.assert_not_called()
        self.assertIn("Serveur visé : TEST", text)
        self.assertIn("Jeton : présent", text)
        self.assertNotIn("TEST-jeton-fictif", text)

    def test_call_reads_status_with_bearer_and_json_headers(self):
        answer = mock.Mock(status_code=200)
        answer.json.return_value = {"status": True, "version": "1.0", "ifu": "TEST0000000000", "nime": "TS01000001",
                                    "tokenValid": "2027-01-31T00:00:00+01:00", "pendingRequestsCount": 0}
        with mock.patch.object(client.requests, "request", return_value=answer) as sent:
            text = self.run_command("--appeler")
        method, url = sent.call_args.args
        headers = sent.call_args.kwargs["headers"]
        self.assertEqual((method, url), ("GET", f"{TEST_URL}/invoice/"))
        self.assertEqual(headers["Authorization"], "Bearer TEST-jeton-fictif")
        self.assertEqual((headers["Content-Type"], headers["Accept"]), ("application/json", "application/json"))
        self.assertIsInstance(sent.call_args.kwargs["timeout"], tuple)
        self.assertIn("NIM : TS01000001", text)  # « nime » de l'exemple de la spécification accepté
        self.assertNotIn("TEST-jeton-fictif", text)

    def test_rejected_token_is_reported_clearly(self):
        with mock.patch.object(client.requests, "request", return_value=mock.Mock(status_code=401)):
            text = self.run_command("--appeler")
        self.assertIn("Jeton refusé", text)
