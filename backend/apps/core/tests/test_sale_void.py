"""Vente faite par erreur : le vendeur l'annule (espèces, délai court), l'admin sans délai (décision d'Eddy, 04/12/2026)."""
from datetime import timedelta
from unittest import mock

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.models import CashHandover, PaymentMethod, Seat, Ticket, TicketStatusHistory, Transaction, User

from .factories import build_operational_context

SELL = "/api/v1/staff/sales/sell/"
VOID = "/api/v1/staff/sales/void/"


class SaleVoidTests(APITestCase):
    def setUp(self):
        self.ctx = build_operational_context()
        self.trip = self.ctx["trip"]
        self.counter = User.objects.create_user(username="guichet_annule", password="secret", role=User.Role.COUNTER)
        self.other = User.objects.create_user(username="guichet_autre", password="secret", role=User.Role.COUNTER)
        self.cash = PaymentMethod.objects.create(code="especes", label="Espèces", active=True)
        self.client.force_authenticate(self.counter)
        seat = self.trip.seats.order_by("number").first()
        response = self.client.post(SELL, {
            "idempotency_key": "vente-erreur-1", "trip": self.trip.pk, "passenger_name": "Essai TEST",
            "passenger_phone": "0100000009", "payment_method": self.cash.pk, "passengers": [{"seat": seat.pk}],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.ticket = Ticket.objects.get(passenger_name="Essai TEST")

    def later(self, minutes):
        return mock.patch("apps.core.sale_void.timezone.now", return_value=timezone.now() + timedelta(minutes=minutes))

    def test_seller_voids_own_cash_sale_seat_freed_and_cash_removed(self):
        self.assertEqual(self.client.get("/api/v1/staff/sales/summary/").json()["ticket_cash_fcfa"], int(self.ticket.amount))
        row = self.client.get("/api/v1/staff/sales/today/").json()[0]
        self.assertTrue(row["can_void"])
        response = self.client.post(VOID, {"ticket": self.ticket.pk, "note": "Vente d'essai TEST"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.Status.CANCELLED)
        self.assertEqual(self.ticket.seat.status, Seat.Status.AVAILABLE)
        self.assertEqual(Transaction.objects.get(ticket=self.ticket).status, Transaction.Status.REFUNDED)
        self.assertEqual(self.client.get("/api/v1/staff/sales/summary/").json()["ticket_cash_fcfa"], 0)
        history = TicketStatusHistory.objects.filter(ticket=self.ticket, to_status=Ticket.Status.CANCELLED).get()
        self.assertEqual((history.changed_by, history.manual), (self.counter, True))
        self.assertIn("Vente d'essai TEST", history.note)
        self.assertEqual(self.ticket.booking.status, "CANCELLED")

    def test_reason_is_required(self):
        self.assertEqual(self.client.post(VOID, {"ticket": self.ticket.pk, "note": " "}, format="json").status_code, 400)
        self.assertEqual(self.client.post(VOID, {"ticket": "abc", "note": "TEST"}, format="json").status_code, 400)

    def test_another_agent_cannot_void(self):
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.post(VOID, {"ticket": self.ticket.pk, "note": "TEST"}, format="json").status_code, 403)
        self.client.force_authenticate(self.ctx["client"])
        self.assertEqual(self.client.post(VOID, {"ticket": self.ticket.pk, "note": "TEST"}, format="json").status_code, 403)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.Status.ISSUED)

    def test_window_for_the_seller_but_not_for_the_admin(self):
        with self.later(16):
            response = self.client.post(VOID, {"ticket": self.ticket.pk, "note": "TEST"}, format="json")
            self.assertEqual(response.status_code, 400)
            self.assertIn("15 minutes", str(response.data))
            self.client.force_authenticate(self.ctx["admin"])
            self.assertEqual(self.client.post(VOID, {"ticket": self.ticket.pk, "note": "TEST"}, format="json").status_code, 200)

    def test_mobile_money_checked_or_closed_cash_are_refused(self):
        payment = Transaction.objects.get(ticket=self.ticket)
        online = PaymentMethod.objects.create(code="FEDAPAY", label="Mobile Money TEST", active=True)
        Transaction.objects.filter(pk=payment.pk).update(payment_method=online)
        response = self.client.post(VOID, {"ticket": self.ticket.pk, "note": "TEST"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Mobile Money", str(response.data))
        Transaction.objects.filter(pk=payment.pk).update(payment_method=self.cash)

        CashHandover.objects.create(
            agent=self.counter, period_start=payment.created_at - timedelta(hours=1), period_end=timezone.now(),
            expected_fcfa=int(payment.amount), declared_fcfa=int(payment.amount), difference_fcfa=0, received_by=self.ctx["admin"],
        )
        response = self.client.post(VOID, {"ticket": self.ticket.pk, "note": "TEST"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("clôturée", str(response.data))
        CashHandover.objects.all().delete()

        Ticket.objects.filter(pk=self.ticket.pk).update(status=Ticket.Status.CHECKED)
        self.assertEqual(self.client.post(VOID, {"ticket": self.ticket.pk, "note": "TEST"}, format="json").status_code, 400)
        self.assertEqual(Transaction.objects.get(pk=payment.pk).status, Transaction.Status.SUCCEEDED)

    def test_admin_removes_the_cash_of_a_ticket_already_cancelled_with_annuler(self):
        """Billet annulé avec « Annuler » avant la mise à jour : la place est libre mais l'argent restait compté."""
        self.client.force_authenticate(self.ctx["admin"])
        response = self.client.post(f"/api/v1/tickets/{self.ticket.pk}/transition/", {"status": "CANCELLED", "note": "Essai TEST"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Transaction.objects.get(ticket=self.ticket).status, Transaction.Status.SUCCEEDED)
        self.client.force_authenticate(self.counter)
        self.assertEqual(self.client.post(VOID, {"ticket": self.ticket.pk, "note": "TEST"}, format="json").status_code, 400)
        self.client.force_authenticate(self.ctx["admin"])
        response = self.client.post(VOID, {"ticket": self.ticket.pk, "note": "Vente d'essai TEST"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Transaction.objects.get(ticket=self.ticket).status, Transaction.Status.REFUNDED)
        last = TicketStatusHistory.objects.filter(ticket=self.ticket).order_by("-pk").first()
        self.assertEqual((last.from_status, last.to_status, last.changed_by, last.manual), ("CANCELLED", "CANCELLED", self.ctx["admin"], True))
        self.assertIn("Encaissement retiré", last.note)
        self.client.force_authenticate(self.counter)
        self.assertEqual(self.client.get("/api/v1/staff/sales/summary/").json()["ticket_cash_fcfa"], 0)
        self.client.force_authenticate(self.ctx["admin"])
        response = self.client.post(VOID, {"ticket": self.ticket.pk, "note": "TEST"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("déjà annulé", str(response.data))
