"""Outil de nettoyage : simulation par défaut, garde-fous, conservation de la configuration et du personnel."""
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase
from django.utils import timezone

from apps.core.management.commands.purge_test_data import PHRASE, plan
from apps.core.models import (
    Booking, CashHandover, Location, Parcel, PaymentMethod, RentalBooking, RentalChange, Seat, SegmentFare, SystemSetting, Ticket,
    Transaction, Trip, User, Vehicle,
)
from apps.core.payments import settle_booking_payment
from apps.core.services import generate_trip_seats, reserve_booking

from .factories import build_operational_context


class PurgeTests(TestCase):
    def setUp(self):
        self.c = build_operational_context()
        cash = PaymentMethod.objects.create(code="CASH", label="Espèces TEST", active=True)
        booking, _ = reserve_booking(
            trip=self.c["trip"], passengers=[{"full_name": "TEST"}], customer=self.c["client"], sold_by=self.c["controller"])
        settle_booking_payment(booking, payment_method=cash, actor=self.c["controller"])
        Parcel.objects.create(sender_name="TEST", sender_phone="0", recipient_name="TEST", recipient_phone="0",
                              origin=self.c["origin"], destination=self.c["destination"], description="TEST", trip=self.c["trip"])
        car = Vehicle.objects.create(category="RENTAL", name="Voiture TEST", capacity=4)
        now = timezone.now()
        rental = RentalBooking.objects.create(vehicle=car, customer=self.c["client"], starts_at=now, ends_at=now + timedelta(days=1))
        RentalChange.objects.create(rental=rental, actor=self.c["admin"])
        cash_row = {"agent": self.c["controller"], "period_start": now - timedelta(hours=1), "period_end": now, "expected_fcfa": 0,
                    "declared_fcfa": 0, "difference_fcfa": 0, "received_by": self.c["admin"]}
        first = CashHandover.objects.create(**cash_row)
        CashHandover.objects.create(**cash_row, corrects=first, note="TEST")
        trip = Trip.objects.create(
            route=self.c["route"], vehicle=self.c["vehicle"],
            departure_at=timezone.localtime().replace(hour=12, minute=30, second=0, microsecond=0) + timedelta(days=1))
        generate_trip_seats(trip)

    def run_it(self, *args):
        out = StringIO()
        call_command("purge_test_data", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_is_the_default_and_deletes_nothing(self):
        before = [queryset.count() for _, queryset in plan()]
        self.assertIn("Simulation", self.run_it("--clients=client", "--heures=12:30"))
        self.assertEqual([queryset.count() for _, queryset in plan()], before)

    def test_backup_and_typed_confirmation_are_required(self):
        with self.assertRaisesMessage(CommandError, "sauvegarde"):
            self.run_it("--supprimer")
        with mock.patch("builtins.input", return_value="oui"), self.assertRaisesMessage(CommandError, "Confirmation"):
            self.run_it("--supprimer", "--sauvegarde-faite")
        self.assertTrue(Ticket.objects.exists())

    def test_staff_account_can_never_be_listed_for_deletion(self):
        for name in ("admin", "controller", "inconnu"):
            with self.assertRaisesMessage(CommandError, "Pas des comptes clients"):
                self.run_it(f"--clients={name}")

    def test_real_run_deletes_sales_and_keeps_configuration(self):
        kept = User.objects.create_user(username="vrai-client", password="secret", role="CLIENT")
        tables = (Location, SegmentFare, Vehicle, PaymentMethod, SystemSetting)
        config = [model.objects.count() for model in tables]
        with mock.patch("builtins.input", return_value=PHRASE), self.assertLogs("apps.core.purge", "WARNING"):
            self.run_it("--supprimer", "--sauvegarde-faite", "--clients=client", "--heures=12:30")
        for model in (Ticket, Booking, Transaction, Parcel, RentalBooking, CashHandover):
            self.assertFalse(model.objects.exists(), model)
        self.assertEqual(config, [model.objects.count() for model in tables])
        self.assertEqual(list(Trip.objects.all()), [self.c["trip"]])
        self.assertFalse(Seat.objects.exclude(status="AVAILABLE").exists())
        self.assertEqual(set(User.objects.values_list("username", flat=True)), {"admin", "controller", kept.username})
