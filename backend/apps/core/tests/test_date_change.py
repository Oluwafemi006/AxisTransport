"""Changement de date gratuit avant le départ : 2 fois au plus, dans les 14 jours, sans aucun paiement."""
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.models import Seat, Ticket, Transaction, Trip, User
from apps.core.services import generate_trip_seats

from .factories import build_operational_context

CHANGE, OPTIONS = "/api/v1/client/reports/change/", "/api/v1/client/reports/change-options/"


class DateChangeTests(APITestCase):
    def setUp(self):
        self.ctx = build_operational_context(trip_date=timezone.localdate() + timedelta(days=1))
        self.trip = self.ctx["trip"]
        self.seat = self.trip.seats.order_by("number").first()
        self.ticket = Ticket.objects.create(
            trip=self.trip, seat=self.seat, customer=self.ctx["client"], passenger_name="TEST Client",
            amount=5000, currency="XOF", status=Ticket.Status.ISSUED,
        )
        Seat.objects.filter(pk=self.seat.pk).update(status=Seat.Status.PAID)
        self.later = [self.trip_in(days) for days in (3, 5, 7)]
        self.client.force_authenticate(self.ctx["client"])

    def trip_in(self, days):
        trip = Trip.objects.create(route=self.trip.route, vehicle=self.trip.vehicle, departure_at=self.trip.departure_at + timedelta(days=days))
        generate_trip_seats(trip)
        return trip

    def change(self, trip):
        return self.client.post(CHANGE, {"ticket": self.ticket.reference, "trip": trip.pk}, format="json")

    def test_two_free_changes_then_refused_and_never_a_payment(self):
        options = self.client.get(OPTIONS, {"ticket": self.ticket.reference}).json()
        self.assertEqual(options["state"]["remaining"], 2)
        self.assertEqual(self.change(self.later[0]).status_code, 200)
        self.assertEqual(self.change(self.later[1]).status_code, 200)
        refused = self.change(self.later[2])
        self.assertEqual(refused.status_code, 400)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.trip_id, self.later[1].pk)
        self.assertFalse(Transaction.objects.exists())  # gratuit
        self.seat.refresh_from_db()
        self.assertEqual(self.seat.status, Seat.Status.AVAILABLE)  # ancienne place libérée

    def test_no_change_once_the_bus_has_left(self):
        Trip.objects.filter(pk=self.trip.pk).update(departure_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.change(self.later[0]).status_code, 400)

    def test_new_date_stays_within_fourteen_days_of_the_original(self):
        far = self.trip_in(15)
        self.assertEqual(self.change(far).status_code, 400)
        self.assertEqual(self.change(self.trip_in(14)).status_code, 200)

    def test_counter_can_change_for_a_client_unless_the_right_is_removed(self):
        counter = User.objects.create_user(username="guichet-date-test", password="TEST-x", role=User.Role.COUNTER)
        self.client.force_authenticate(counter)
        body = {"ticket": self.ticket.reference, "trip": self.later[0].pk}
        self.assertEqual(self.client.post("/api/v1/staff/reports/change/", body, format="json").status_code, 200)
        from apps.core.models import StaffGrant

        StaffGrant.objects.create(user=counter, key="action:reporter", allowed=False)
        body["trip"] = self.later[1].pk
        self.assertEqual(self.client.post("/api/v1/staff/reports/change/", body, format="json").status_code, 403)
