from datetime import datetime, time, timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.models import Route, Seat, Trip, Vehicle
from apps.core.services import generate_trip_seats

from .factories import build_operational_context


class PlanningRealignTests(APITestCase):
    """Sens alterné souple : un changement de sens ou un jour de repos recale les jours suivants."""

    def setUp(self):
        context = build_operational_context()
        self.go = context["route"]
        self.back = Route.objects.create(origin=self.go.destination, destination=self.go.origin)
        # Car TEST à part : le départ du contexte (aujourd'hui) ne se mêle pas au planning testé.
        self.bus = Vehicle.objects.create(category=Vehicle.Category.BUS, name="Car TEST planning", capacity=4)
        self.client.force_authenticate(context["admin"])
        start = timezone.localdate() + timedelta(days=2)
        routes = [self.go, self.back, self.go, self.back]
        self.trips = []
        for index, route in enumerate(routes):
            departure = timezone.make_aware(datetime.combine(start + timedelta(days=index), time(7, 0)))
            trip = Trip.objects.create(route=route, vehicle=self.bus, departure_at=departure)
            generate_trip_seats(trip)
            self.trips.append(trip)

    def routes(self):
        return [Trip.objects.get(pk=trip.pk).route_id for trip in self.trips]

    def test_new_direction_flips_the_following_days(self):
        first = self.trips[0]
        response = self.client.patch(
            f"/api/v1/trips/{first.pk}/", {"route": self.back.pk, "realign_following": True}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.routes(), [self.back.pk, self.go.pk, self.back.pk, self.go.pk])
        self.assertEqual(len(response.data["realignment"]["changed"]), 3)

    def test_without_the_option_only_that_day_changes(self):
        self.client.patch(f"/api/v1/trips/{self.trips[0].pk}/", {"route": self.back.pk}, format="json")
        self.assertEqual(self.routes(), [self.back.pk, self.back.pk, self.go.pk, self.back.pk])

    def test_a_following_day_can_still_be_changed_by_hand(self):
        self.client.patch(f"/api/v1/trips/{self.trips[0].pk}/", {"route": self.back.pk, "realign_following": True}, format="json")
        response = self.client.patch(f"/api/v1/trips/{self.trips[2].pk}/", {"route": self.go.pk}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.routes(), [self.back.pk, self.go.pk, self.go.pk, self.go.pk])

    def test_rest_day_cancels_and_the_bus_leaves_from_where_it_stayed(self):
        # Repos le 2e jour : le car, arrivé au bout de l'aller, repart de là le 3e jour.
        response = self.client.post(f"/api/v1/trips/{self.trips[1].pk}/rest/")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Trip.objects.get(pk=self.trips[1].pk).status, Trip.Status.CANCELLED)
        routes = self.routes()
        self.assertEqual([routes[0], routes[2], routes[3]], [self.go.pk, self.back.pk, self.go.pk])

    def test_a_day_with_sales_is_never_flipped_but_reported(self):
        sold = self.trips[1]
        seat = sold.seats.first()
        seat.status = Seat.Status.PAID
        seat.save()
        response = self.client.patch(
            f"/api/v1/trips/{self.trips[0].pk}/", {"route": self.back.pk, "realign_following": True}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Trip.objects.get(pk=sold.pk).route_id, self.back.pk)
        self.assertEqual([item["id"] for item in response.data["realignment"]["to_check"]], [sold.pk])

    def test_changing_the_bus_no_longer_crashes(self):
        other = Vehicle.objects.create(category=Vehicle.Category.BUS, name="Car TEST 2", capacity=3)
        response = self.client.patch(f"/api/v1/trips/{self.trips[0].pk}/", {"vehicle": other.pk}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        trip = Trip.objects.get(pk=self.trips[0].pk)
        self.assertEqual(trip.vehicle_id, other.pk)
        self.assertEqual(trip.seats.count(), 3, list(trip.seats.values_list("number", "status")))
