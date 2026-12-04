"""Sièges en trop après une baisse de capacité du car (45 → 43 en production, constaté le 04/12/2026)."""
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from apps.core.models import Seat, Vehicle

from .factories import build_operational_context


class RemoveExtraSeatsTests(TestCase):
    def setUp(self):
        self.ctx = build_operational_context()
        self.trip = self.ctx["trip"]
        self.assertEqual(self.trip.seats.count(), 4)
        Vehicle.objects.filter(pk=self.trip.vehicle_id).update(capacity=2, controller_seats=0, sellable_seats=None)

    def run_command(self, *args):
        out = StringIO()
        call_command("remove_extra_seats", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_lists_without_deleting(self):
        output = self.run_command()
        self.assertIn("2 siège(s) à retirer", output)
        self.assertEqual(self.trip.seats.count(), 4)

    def test_apply_removes_free_extra_seats_and_keeps_used_ones(self):
        Seat.objects.filter(trip=self.trip, number="4").update(status=Seat.Status.PAID)
        output = self.run_command("--apply")
        self.assertIn("1 siège(s) retiré(s) ; 1 gardé(s)", output)
        self.assertEqual(sorted(self.trip.seats.values_list("number", flat=True)), ["1", "2", "4"])
