"""Alerte de /admin « aucun départ demain », et ce que fait le bouton « Générer » du planning."""
from datetime import datetime, time, timedelta
from unittest import mock

from django.core.management import CommandError, call_command
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.models import Trip, WeeklySchedule
from apps.core.services import generate_trip_seats, reserve_booking

from .factories import build_operational_context

TOMORROW = "/api/v1/weekly-schedules/tomorrow/"
GENERATE = "/api/v1/weekly-schedules/generate-trips/"


class TomorrowAlertTests(APITestCase):
    def setUp(self):
        self.c = build_operational_context()
        self.day = timezone.localdate() + timedelta(days=1)
        self.client.force_authenticate(self.c["admin"])

    def trip(self, hour=7, minute=0, day=None, **extra):
        departure = timezone.make_aware(datetime.combine(day or self.day, time(hour, minute)))
        return Trip.objects.create(route=self.c["route"], vehicle=self.c["vehicle"], departure_at=departure, **extra)

    def plan(self, day=None, **extra):
        return WeeklySchedule.objects.create(
            **{"day_of_week": (day or self.day).weekday(), "departure_time": time(7, 0), "route": self.c["route"],
               "vehicle": self.c["vehicle"], **extra})

    def read(self):
        return self.client.get(TOMORROW).json()

    def test_no_departure_then_one(self):
        self.assertEqual(self.read(), {"date": self.day.isoformat(), "departures": 0, "without_seats": 0, "planned": False, "duplicates": []})
        self.plan()
        self.assertTrue(self.read()["planned"])
        generate_trip_seats(self.trip())
        self.assertEqual((self.read()["departures"], self.read()["without_seats"]), (1, 0))

    def test_cancelled_is_no_departure_and_missing_seats_are_seen(self):
        self.trip(status=Trip.Status.CANCELLED)
        self.assertEqual(self.read()["departures"], 0)
        self.trip()
        self.assertEqual((self.read()["departures"], self.read()["without_seats"]), (1, 1))

    def test_rest_day_is_not_planned(self):
        self.plan(is_active=False)
        self.assertFalse(self.read()["planned"])

    def test_tomorrow_is_the_benin_day(self):
        # 23:30 UTC le 30 novembre : déjà le 1er décembre au Bénin, demain est donc le 2.
        late = datetime(2026, 11, 30, 23, 30, tzinfo=timezone.get_fixed_timezone(0))
        generate_trip_seats(self.trip(0, 30, day=late.date() + timedelta(days=2)))
        with mock.patch("django.utils.timezone.now", return_value=late):
            info = self.read()
        self.assertEqual((info["date"], info["departures"]), ("2026-12-02", 1))

    def test_staff_only(self):
        # Le guichet et le contrôleur lisent aussi l'alerte (décision du 18/12/2026) ; un client, non.
        self.client.force_authenticate(self.c["controller"])
        self.assertEqual(self.client.get(TOMORROW).status_code, 200)
        for user in (self.c["client"], None):
            self.client.force_authenticate(user)
            self.assertIn(self.client.get(TOMORROW).status_code, (401, 403))

    def test_same_bus_twice_the_same_day_is_reported(self):
        self.trip(7)
        self.trip(12)
        self.trip(7, day=self.day + timedelta(days=1))
        rows = self.read()["duplicates"]
        self.assertEqual([(row["date"], row["count"]) for row in rows], [(self.day.isoformat(), 2)])
        Trip.objects.filter(departure_at__hour__gte=11).update(status=Trip.Status.CANCELLED)
        self.assertEqual(self.read()["duplicates"], [])

    # ── Bouton « Générer » ──
    def generate(self):
        return self.client.post(GENERATE, {"weeks": 4}, format="json").json()["created"]

    def test_button_works_after_sales_and_covers_28_days_including_today(self):
        generate_trip_seats(self.trip())
        reserve_booking(trip=Trip.objects.order_by("-departure_at").first(), passengers=[{"full_name": "TEST"}])
        with self.assertRaises(CommandError):
            call_command("init_weekly_schedule")
        Trip.objects.filter(bookings__isnull=True).delete()
        for number in range(7):
            WeeklySchedule.objects.create(day_of_week=number, departure_time=time(23, 58), route=self.c["route"], vehicle=self.c["vehicle"])
        with mock.patch("django.utils.timezone.now", return_value=timezone.make_aware(datetime.combine(self.day, time(6, 0)))):
            self.assertEqual(self.generate(), 28)
            self.assertEqual(self.generate(), 0)
        last = Trip.objects.order_by("-departure_at").first()
        self.assertEqual(timezone.localdate(last.departure_at), self.day + timedelta(days=27))
        self.assertEqual(last.seats.count(), self.c["vehicle"].capacity)

    def test_existing_departure_at_another_time_gets_a_second_one(self):
        """Comportement constaté : seule la même heure est reconnue comme déjà créée."""
        self.plan()
        self.trip(12, 30)
        self.generate()
        self.assertEqual(Trip.objects.filter(departure_at__date=self.day).count(), 2)

    def test_cancelled_departure_is_recreated(self):
        """Comportement constaté : un départ annulé est recréé par le bouton."""
        self.plan()
        cancelled = self.trip(status=Trip.Status.CANCELLED)
        self.generate()
        self.assertEqual(Trip.objects.filter(departure_at=cancelled.departure_at).exclude(pk=cancelled.pk).count(), 1)
