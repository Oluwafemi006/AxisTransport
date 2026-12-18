"""Espace client : un billet reste visible jusqu'à la fin de sa validité (voyage + 14 jours), puis disparaît."""
from datetime import datetime, time, timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.models import Ticket, Trip
from apps.core.services import generate_trip_seats

from .factories import build_operational_context


class ClientTicketWindowTests(APITestCase):
    def setUp(self):
        self.ctx = build_operational_context()
        self.client.force_authenticate(self.ctx["client"])

    def ticket_on(self, days_ago):
        day = timezone.localdate() - timedelta(days=days_ago)
        trip = Trip.objects.create(
            route=self.ctx["route"], vehicle=self.ctx["vehicle"],
            departure_at=timezone.make_aware(datetime.combine(day, time(7, 0))),
        )
        generate_trip_seats(trip)
        return Ticket.objects.create(
            trip=trip, seat=trip.seats.first(), customer=self.ctx["client"], passenger_name="TEST Client",
            amount=1000, currency="XOF", status=Ticket.Status.CHECKED,
        )

    def test_scanned_ticket_stays_until_the_end_of_validity_then_disappears(self):
        recent = self.ticket_on(14)
        old = self.ticket_on(15)
        ids = [row["id"] for row in self.client.get("/api/v1/client/tickets/").json()["results"]]
        self.assertIn(recent.pk, ids)
        self.assertNotIn(old.pk, ids)
        self.assertEqual(self.client.get(f"/api/v1/client/tickets/{old.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/client/tickets/{recent.pk}/").status_code, 200)
