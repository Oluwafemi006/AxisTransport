"""Historique par date : l'agent fait le point sur n'importe quel jour passé (ventes, espèces, colis)."""
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.models import Booking, PaymentMethod, Transaction, User

from .factories import build_operational_context

SELL, SOLD, SUMMARY = "/api/v1/staff/sales/sell/", "/api/v1/staff/sales/today/", "/api/v1/staff/sales/summary/"


class StaffHistoryTests(APITestCase):
    def setUp(self):
        self.ctx = build_operational_context()
        self.counter = User.objects.create_user(username="guichet-historique-test", password="TEST-x", role=User.Role.COUNTER)
        self.cash = PaymentMethod.objects.create(code="especes-test", label="Espèces TEST", active=True)
        self.client.force_authenticate(self.counter)
        seat = self.ctx["trip"].seats.order_by("number").first()
        response = self.client.post(SELL, {
            "idempotency_key": "test-historique-001", "payment_method": self.cash.pk, "trip": self.ctx["trip"].pk,
            "seat": seat.pk, "passenger_name": "TEST Hier", "passenger_phone": "0190000099"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        # La vente est datée d'il y a 40 jours : l'agent doit pouvoir la retrouver.
        self.day = timezone.localdate() - timedelta(days=40)
        moment = timezone.now() - timedelta(days=40)
        Booking.objects.update(created_at=moment)
        Transaction.objects.update(created_at=moment)

    def test_a_past_day_shows_its_sales_and_cash(self):
        self.assertEqual(self.client.get(SOLD).json(), [])  # aujourd'hui : rien
        rows = self.client.get(SOLD, {"date": self.day.isoformat()}).json()
        self.assertEqual([row["passenger_name"] for row in rows], ["TEST Hier"])
        summary = self.client.get(SUMMARY, {"date": self.day.isoformat()}).json()
        self.assertEqual((summary["sold_tickets"], summary["date"]), (1, self.day.isoformat()))
        self.assertGreater(summary["cash_fcfa"], 0)

    def test_future_or_invalid_date_is_refused_clearly(self):
        future = (timezone.localdate() + timedelta(days=1)).isoformat()
        for value in (future, "hier", "2026-13-40"):
            with self.subTest(value=value):
                response = self.client.get(SUMMARY, {"date": value})
                self.assertEqual(response.status_code, 400)
                self.assertIn("date", response.data)

    def test_an_agent_never_sees_another_agents_day(self):
        other = User.objects.create_user(username="autre-guichet-test", password="TEST-x", role=User.Role.COUNTER)
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(SOLD, {"date": self.day.isoformat()}).json(), [])
        self.assertEqual(self.client.get(SUMMARY, {"date": self.day.isoformat()}).json()["sold_tickets"], 0)

    def test_admin_sees_every_agents_point_for_a_day(self):
        self.client.force_authenticate(self.ctx["admin"])
        data = self.client.get("/api/v1/staff/sales/points/", {"date": self.day.isoformat()}).json()
        self.assertEqual([row["agent_name"] for row in data["agents"]], ["guichet-historique-test"])
        self.assertEqual(data["agents"][0]["sold_tickets"], 1)
        self.assertGreater(data["agents"][0]["cash_fcfa"], 0)

    def test_an_agent_cannot_see_everyones_point(self):
        response = self.client.get("/api/v1/staff/sales/points/", {"date": self.day.isoformat()})
        self.assertEqual(response.status_code, 403)

    def test_admin_opens_one_agents_day_and_an_agent_only_sees_his_own(self):
        other = User.objects.create_user(username="autre-agent-test", password="TEST-x", role=User.Role.COUNTER)
        query = {"date": self.day.isoformat(), "agent": self.counter.pk}
        self.client.force_authenticate(self.ctx["admin"])
        rows = self.client.get(SOLD, query).json()
        self.assertEqual([(row["passenger_name"], row["payment"]) for row in rows], [("TEST Hier", "Espèces TEST")])
        self.assertEqual(self.client.get(SOLD, {**query, "agent": other.pk}).json(), [])
        self.assertEqual(self.client.get("/api/v1/staff/sales/parcels/", query).status_code, 200)
        for unknown in ("abc", self.ctx["client"].pk):
            self.assertEqual(self.client.get(SOLD, {**query, "agent": unknown}).status_code, 400)
        # Un agent qui demande la journée d'un collègue reçoit toujours la sienne.
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(SOLD, query).json(), [])
