"""Manifeste d'un départ : tout le personnel le voit, aucun montant, places par tronçon (décision d'Eddy, 03/12/2026)."""
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.models import PaymentMethod, Ticket, User

from .factories import build_operational_context

MANIFEST = "/api/v1/staff/manifest/"


class ManifestTests(APITestCase):
    def setUp(self):
        self.ctx = build_operational_context()
        self.trip = self.ctx["trip"]
        self.counter = User.objects.create_user(username="guichet_manifeste", password="secret", role=User.Role.COUNTER)
        self.cash = PaymentMethod.objects.create(code="especes", label="Espèces", active=True)
        self.client.force_authenticate(self.counter)
        seats = list(self.trip.seats.order_by("number"))
        response = self.client.post("/api/v1/staff/sales/sell/", {
            "idempotency_key": "vente-manifeste-1", "trip": self.trip.pk, "passenger_name": "Awa TEST",
            "passenger_phone": "0100000001", "payment_method": self.cash.pk, "boarding_point_name": "Gare TEST",
            "passengers": [{"seat": seats[0].pk}, {"seat": seats[1].pk, "full_name": "Kofi TEST"}],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)

    def test_every_staff_role_sees_the_manifest_but_not_clients(self):
        for user, code in ((self.counter, 200), (self.ctx["controller"], 200), (self.ctx["admin"], 200), (self.ctx["client"], 403)):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(MANIFEST, {"trip": self.trip.pk}).status_code, code)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(MANIFEST).status_code, 401)

    def test_passengers_counts_and_places_without_any_amount(self):
        data = self.client.get(MANIFEST, {"trip": self.trip.pk}).json()
        self.assertEqual([row["name"] for row in data["passengers"]], ["Awa TEST", "Kofi TEST"])
        self.assertEqual(data["seats"]["occupied"], 2)
        self.assertEqual(data["seats"]["paid"], 2)
        self.assertEqual(data["boarding"], [{"city": "Ville départ", "point": "Gare TEST", "count": 2}])
        self.assertEqual(data["legs"][0]["on_board"], 2)
        self.assertNotIn("amount", str(data))
        self.assertNotIn("6500", str(data))

    def test_cancelled_and_expired_tickets_free_their_seat(self):
        first, second = Ticket.objects.order_by("seat__number")
        Ticket.objects.filter(pk=first.pk).update(status=Ticket.Status.CANCELLED)
        Ticket.objects.filter(pk=second.pk).update(status=Ticket.Status.HELD, reservation_expires_at=timezone.now() - timedelta(minutes=1))
        data = self.client.get(MANIFEST, {"trip": self.trip.pk}).json()
        self.assertEqual(data["passengers"], [])
        self.assertEqual(data["legs"][0]["on_board"], 0)

    def test_departures_list_and_unknown_departure(self):
        rows = self.client.get(MANIFEST).json()
        self.assertIn(self.trip.pk, [row["id"] for row in rows])
        self.assertEqual(self.client.get(MANIFEST, {"trip": "abc"}).status_code, 400)
        self.assertEqual(self.client.get(MANIFEST, {"trip": 999999}).status_code, 400)
