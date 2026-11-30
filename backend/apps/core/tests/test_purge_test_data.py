"""Outil de nettoyage : simulation par défaut, garde-fous, conservation de la configuration et du personnel."""
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from apps.core.axis import refuse_if_sales_exist
from apps.core.cash_closing import close_cash, correct_cash
from apps.core.management.commands.purge_test_data import PHRASE, plan
from apps.core.models import (
    Booking, CashHandover, ClientNotification, EmergencyContactChange, Location, Parcel, PaymentAttempt, PaymentMethod, RentalBooking,
    RentalChange, SaleTermsAcceptance, Seat, SegmentFare, SystemSetting, Ticket, TicketReport, Transaction, Trip, User, Vehicle,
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


class PurgeNewTablesTests(TestCase):
    """Reports, remises de caisse, notifications, conditions acceptées : tout part, et l'application resservira aussitôt."""

    def setUp(self):
        self.c = build_operational_context()
        self.cash = PaymentMethod.objects.create(code="CASH", label="Espèces TEST", active=True)
        now = timezone.now()
        Trip.objects.filter(pk=self.c["trip"].pk).update(departure_at=now + timedelta(hours=1))
        self.c["trip"].refresh_from_db()
        self.target = self.make_trip(12, 30)
        for state in ("DONE", "PENDING", "REFUND_DUE", "EXPIRED"):
            booking, _ = reserve_booking(
                trip=self.c["trip"], passengers=[{"full_name": "TEST"}], customer=self.c["client"], sold_by=self.c["controller"])
            settle_booking_payment(booking, payment_method=self.cash, actor=self.c["controller"])
            ticket = booking.tickets.get()
            seat = self.target.seats.filter(status="AVAILABLE").first()
            online = state != "DONE"
            TicketReport.objects.create(
                ticket=ticket, actor=self.c["controller"], channel="CONTROLLER", payment_method=self.cash, cash=not online,
                amount=1000, status=state, external_id=f"TEST-{state}" if online else "", old_trip=self.c["trip"], new_trip=self.target,
                old_departure_at=now, new_departure_at=self.target.departure_at, old_seat="1", seat=seat, new_seat=seat.number,
                hold_expires_at=now + timedelta(minutes=10), done_at=now if state == "DONE" else None)
            Seat.objects.filter(pk=seat.pk).update(status="PAID" if state == "DONE" else "HELD", hold_expires_at=now)
            if online:
                PaymentAttempt.objects.create(provider="FEDAPAY", external_id=f"TEST-{state}", ticket=ticket, amount=1000, currency="XOF")
            ClientNotification.objects.create(user=self.c["client"], kind="TICKET_MISSED", text="TEST", ticket=ticket, trip=self.c["trip"])
            SaleTermsAcceptance.objects.create(version="TEST", channel="site", booking=booking)
            SaleTermsAcceptance.objects.create(version="TEST", channel="app", ticket=ticket)
            EmergencyContactChange.objects.create(booking=booking, changed_by=self.c["controller"])
        row = close_cash(agent=self.c["controller"], declared=0, received_by=self.c["admin"])
        correct_cash(original=row, declared=5000, received_by=self.c["admin"], note="TEST")

    def make_trip(self, hour, minute, days=1):
        departure = timezone.localtime().replace(hour=hour, minute=minute, second=0, microsecond=0) + timedelta(days=days)
        trip = Trip.objects.create(route=self.c["route"], vehicle=self.c["vehicle"], departure_at=departure)
        generate_trip_seats(trip)
        return trip

    def purge(self, *args):
        call_command("purge_test_data", *args, stdout=StringIO())

    def test_simulation_changes_nothing_then_everything_goes(self):
        before = [queryset.count() for _, queryset in plan(["client"], [])]
        self.purge("--clients=client", "--heures=12:30")
        self.assertEqual([queryset.count() for _, queryset in plan(["client"], [])], before)
        with mock.patch("builtins.input", return_value=PHRASE), self.assertLogs("apps.core.purge", "WARNING"):
            self.purge("--supprimer", "--sauvegarde-faite", "--clients=client", "--heures=12:30")
        for model in (TicketReport, ClientNotification, SaleTermsAcceptance, EmergencyContactChange, PaymentAttempt, CashHandover,
                      Ticket, Booking, Transaction):
            self.assertFalse(model.objects.exists(), model)
        connection.check_constraints()
        # Le planning peut de nouveau générer ; une vente, puis une clôture repartent de zéro.
        refuse_if_sales_exist("TEST")
        self.assertFalse(Trip.objects.filter(pk=self.target.pk).exists())
        trip = self.make_trip(7, 0, days=2)
        booking, _ = reserve_booking(trip=trip, passengers=[{"full_name": "TEST"}], sold_by=self.c["controller"])
        settle_booking_payment(booking, payment_method=self.cash, actor=self.c["controller"])
        self.assertEqual(close_cash(agent=self.c["controller"], declared=0, received_by=self.c["admin"]).expected_fcfa, 1000)

    def test_a_protected_row_cancels_the_whole_deletion(self):
        """Report vers un départ supprimé puis échec : tout ou rien."""
        before = [queryset.count() for _, queryset in plan(["client"], [])]
        with mock.patch("builtins.input", return_value=PHRASE), mock.patch.object(Seat.objects, "update", side_effect=RuntimeError("TEST")):
            with self.assertRaises(RuntimeError):
                self.purge("--supprimer", "--sauvegarde-faite", "--clients=client", "--heures=12:30")
        self.assertEqual([queryset.count() for _, queryset in plan(["client"], [])], before)
