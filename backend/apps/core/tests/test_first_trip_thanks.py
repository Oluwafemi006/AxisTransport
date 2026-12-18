"""Remerciement dans l'espace client après le premier voyage (une seule fois)."""
from datetime import datetime, time, timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.models import ClientNotification, Ticket, Trip
from apps.core.services import generate_trip_seats

from .factories import build_operational_context

NOTIFICATIONS = "/api/v1/client/notifications/"


class FirstTripThanksTests(APITestCase):
    def setUp(self):
        self.ctx = build_operational_context()
        self.client.force_authenticate(self.ctx["client"])

    def ticket(self, days_ago, status):
        day = timezone.localdate() - timedelta(days=days_ago)
        trip = Trip.objects.create(
            route=self.ctx["route"], vehicle=self.ctx["vehicle"],
            departure_at=timezone.make_aware(datetime.combine(day, time(7, 0))),
        )
        generate_trip_seats(trip)
        return Ticket.objects.create(
            trip=trip, seat=trip.seats.first(), customer=self.ctx["client"], passenger_name="TEST Client",
            amount=1000, currency="XOF", status=status,
        )

    def thanks(self):
        return [row for row in self.client.get(NOTIFICATIONS).json() if row["kind"] == "FIRST_TRIP_THANKS"]

    def test_thanks_once_after_the_first_scanned_trip(self):
        self.ticket(1, Ticket.Status.CHECKED)
        self.ticket(0, Ticket.Status.CHECKED)
        self.assertEqual(len(self.thanks()), 1)
        self.assertEqual(len(self.thanks()), 1)  # jamais deux fois

    def test_no_thanks_before_the_trip_day_is_over_or_without_scan(self):
        self.ticket(0, Ticket.Status.CHECKED)  # voyage d'aujourd'hui, pas terminé
        self.ticket(2, Ticket.Status.ISSUED)  # jamais scanné
        self.assertEqual(self.thanks(), [])

    def test_thanks_as_soon_as_the_controller_ends_the_trip(self):
        ticket = self.ticket(0, Ticket.Status.CHECKED)
        Trip.objects.filter(pk=ticket.trip_id).update(status=Trip.Status.COMPLETED)
        self.assertEqual(len(self.thanks()), 1)
        self.assertEqual(ClientNotification.objects.get(kind="FIRST_TRIP_THANKS").ticket_id, ticket.pk)
