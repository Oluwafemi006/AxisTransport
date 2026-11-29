"""Clôture de caisse : période du service, montant attendu (espèces de l'agent), corrections, pas de doublon."""
import threading
from datetime import timedelta
from decimal import Decimal

from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.cash_closing import close_cash
from apps.core.models import Booking, CashHandover, Parcel, PaymentMethod, Transaction, Trip, User
from apps.core.payments import settle_booking_payment
from apps.core.services import generate_trip_seats

from .factories import build_operational_context
from .test_payment_security import make_booking

URL = "/api/v1/cash-handovers/"


class CashClosingTests(APITestCase):
    def setUp(self):
        self.context = build_operational_context()
        self.agent = User.objects.create_user(username="guichet-caisse-test", password="TEST-x", role=User.Role.COUNTER)
        self.cash = PaymentMethod.objects.create(code="especes-test", label="Espèces TEST", active=True)
        self.momo = PaymentMethod.objects.create(code="fedapay", label="Mobile Money TEST", active=True)
        self.client.force_authenticate(self.context["admin"])

    def sale(self, amount, method=None, offset=0):
        booking = make_booking(self.context, seats=1, offset=offset)
        Booking.objects.filter(pk=booking.pk).update(sold_by=self.agent)
        ticket = booking.tickets.get()
        Transaction.objects.create(payment_method=method or self.cash, amount=Decimal(amount), status=Transaction.Status.SUCCEEDED, ticket=ticket)

    def close(self, declared, agent=None):
        return self.client.post(URL, {"agent": (agent or self.agent).pk, "declared_fcfa": declared}, format="json")

    def test_expected_counts_only_this_agent_cash(self):
        self.sale(3000)
        self.sale(5000, method=self.momo, offset=1)
        response = self.close(2500)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual((response.data["expected_fcfa"], response.data["declared_fcfa"], response.data["difference_fcfa"]), (3000, 2500, -500))

    def test_next_closure_starts_where_the_previous_ended(self):
        self.sale(3000)
        first = self.close(3000).data
        self.sale(1000, offset=1)
        second = self.close(1000).data
        self.assertEqual(second["period_start"], first["period_end"])
        self.assertEqual(second["expected_fcfa"], 1000)

    def test_same_period_cannot_be_closed_twice(self):
        self.sale(3000)
        row = CashHandover.objects.get(pk=self.close(3000).data["id"])
        with self.assertRaises(Exception):
            CashHandover.objects.create(agent=self.agent, period_start=row.period_start, period_end=row.period_end,
                                        expected_fcfa=0, declared_fcfa=0, difference_fcfa=0, received_by=self.context["admin"])

    def test_correction_adds_a_row_and_keeps_the_original(self):
        self.sale(3000)
        original = self.close(2000).data
        self.assertEqual(self.client.post(f"{URL}{original['id']}/correct/", {"declared_fcfa": 3000}, format="json").status_code, 400)
        corrected = self.client.post(f"{URL}{original['id']}/correct/", {"declared_fcfa": 3000, "note": "Billet de 1000 oublié TEST"}, format="json")
        self.assertEqual(corrected.status_code, 201, corrected.data)
        self.assertEqual((corrected.data["corrects"], corrected.data["difference_fcfa"]), (original["id"], 0))
        self.assertEqual(CashHandover.objects.get(pk=original["id"]).declared_fcfa, 2000)
        self.assertIn(self.client.patch(f"{URL}{original['id']}/", {"declared_fcfa": 1}, format="json").status_code, (404, 405))
        self.assertIn(self.client.delete(f"{URL}{original['id']}/").status_code, (404, 405))

    def test_agents_cannot_see_or_record_closures(self):
        self.sale(3000)
        for user in (self.agent, self.context["controller"], self.context["client"]):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(URL).status_code, 403)
            self.assertEqual(self.close(3000).status_code, 403)

    def test_only_counter_or_controller_can_be_closed(self):
        self.assertEqual(self.close(0, agent=self.context["client"]).status_code, 400)
        self.assertEqual(self.close("TEST").status_code, 400)


class CashBreakdownTests(APITestCase):
    """Chaque catégorie d'espèces, par les vrais chemins d'encaissement."""

    def setUp(self):
        self.c = build_operational_context()
        self.cash = PaymentMethod.objects.create(code="CASH", label="Espèces TEST", active=True)
        self.momo = PaymentMethod.objects.create(code="FEDAPAY", label="Mobile Money", active=True)
        self.agent = User.objects.create_user(username="test-agent", password="secret", role=User.Role.COUNTER)
        self.other = User.objects.create_user(username="test-autre", password="secret", role=User.Role.COUNTER)

    def total(self, agent=None):
        from apps.core.cash_closing import cash_breakdown

        agent = agent or self.agent
        return cash_breakdown(agent, timezone.now() - timedelta(hours=1), timezone.now() + timedelta(hours=1))

    def sell(self, agent, number):
        self.client.force_authenticate(agent)
        seat = self.c["trip"].seats.get(number=str(number))
        response = self.client.post("/api/v1/staff/sales/sell/", {
            "idempotency_key": f"test-caisse-{number}", "payment_method": self.cash.pk, "trip": self.c["trip"].pk, "seat": seat.pk,
            "passenger_name": "TEST", "passenger_phone": "90000099"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)

    def parcel(self, amount=2000):
        return Parcel.objects.create(
            sender_name="TEST", sender_phone="0", recipient_name="TEST", recipient_phone="0", origin=self.c["origin"],
            destination=self.c["destination"], description="TEST", amount=amount)

    def test_tickets_parcels_and_reports_add_up_and_belong_to_the_agent(self):
        from apps.core.models import TicketReport

        self.sell(self.agent, 1)
        self.client.force_authenticate(self.agent)
        self.client.post(f"/api/v1/parcels/{self.parcel().pk}/pay/", {"payment_method": self.cash.pk}, format="json")
        ticket = Booking.objects.get().tickets.get()
        now = timezone.now()
        common = dict(ticket=ticket, actor=self.agent, channel="COUNTER", amount=1000, old_trip=ticket.trip, new_trip=ticket.trip,
                      old_departure_at=now, new_departure_at=now, old_seat="1", seat=ticket.seat, new_seat="1", hold_expires_at=now)
        TicketReport.objects.create(**common, payment_method=self.cash, cash=True, status="DONE", done_at=now)
        TicketReport.objects.create(**common, payment_method=self.momo, cash=False, status="DONE", done_at=now)
        TicketReport.objects.create(**common, payment_method=self.cash, cash=True, status="EXPIRED")
        self.assertEqual(self.total(), {
            "tickets_fcfa": 1000, "reports_fcfa": 1000, "parcels_fcfa": 2000, "other_fcfa": 0, "total_fcfa": 4000})
        self.assertEqual(self.total(self.other)["total_fcfa"], 0)
        # Résumé de l'agent, bilan de l'admin et clôture : le même montant.
        summary = self.client.get("/api/v1/staff/sales/summary/").json()
        self.assertEqual((summary["cash_fcfa"], summary["ticket_cash_fcfa"], summary["report_cash_fcfa"], summary["parcel_cash_fcfa"]),
                         (4000, 1000, 1000, 2000))
        from apps.core.reporting import agent_rows

        today = timezone.localdate()
        self.assertEqual(next(r["cash_fcfa"] for r in agent_rows(today, today) if r["id"] == self.agent.pk), 4000)
        self.client.force_authenticate(self.c["admin"])
        row = self.client.post(URL, {"agent": self.agent.pk, "declared_fcfa": 3500}, format="json").data
        self.assertEqual((row["expected_fcfa"], row["difference_fcfa"], row["breakdown"]["parcels_fcfa"]), (4000, -500, 2000))

    def test_mobile_money_parcel_is_not_cash(self):
        parcel = self.parcel()
        Transaction.objects.create(payment_method=self.momo, amount=2000, status=Transaction.Status.SUCCEEDED, parcel=parcel, collected_by=self.agent)
        self.assertEqual(self.total()["total_fcfa"], 0)

    def test_cash_taken_on_a_client_booking_counts_for_the_agent_who_took_it(self):
        booking = make_booking(self.c, seats=2)
        settle_booking_payment(booking, payment_method=self.cash, actor=self.agent)
        self.assertEqual(self.total()["tickets_fcfa"], 2000)

    def test_cash_goes_to_the_collector_not_to_the_seller(self):
        booking = make_booking(self.c, seats=1)
        Booking.objects.filter(pk=booking.pk).update(sold_by=self.other)
        settle_booking_payment(Booking.objects.get(pk=booking.pk), payment_method=self.cash, actor=self.agent)
        self.assertEqual((self.total()["tickets_fcfa"], self.total(self.other)["tickets_fcfa"]), (1000, 0))

    def test_old_counter_route_is_counted(self):
        self.client.force_authenticate(self.agent)
        seat = self.c["trip"].seats.get(number="2")
        response = self.client.post("/api/v1/staff/tickets/sell_counter/", {
            "trip_id": self.c["trip"].pk, "seat_id": seat.pk, "passenger_name": "TEST", "payment_method": self.cash.pk}, format="json")
        self.assertIn(response.status_code, (200, 201), response.data)
        self.assertEqual((self.total()["tickets_fcfa"], Booking.objects.get().sold_by), (1000, self.agent))

    @override_settings(AXIS_EMERGENCY_CONTACT_DEFAULT=True)
    def test_old_counter_route_requires_the_emergency_contact(self):
        self.client.force_authenticate(self.agent)
        seat = self.c["trip"].seats.get(number="2")
        response = self.client.post("/api/v1/staff/tickets/sell_counter/", {
            "trip_id": self.c["trip"].pk, "seat_id": seat.pk, "passenger_name": "TEST", "payment_method": self.cash.pk}, format="json")
        self.assertEqual((response.status_code, response.data["code"]), (400, "emergency_contact_required"))

    def test_agent_list_hides_the_expected_amount(self):
        self.sell(self.agent, 1)
        self.client.force_authenticate(self.agent)
        self.assertEqual(self.client.get(f"{URL}agents/").status_code, 403)
        self.client.force_authenticate(self.c["admin"])
        rows = self.client.get(f"{URL}agents/").json()
        self.assertIn(self.agent.pk, [row["id"] for row in rows])
        self.assertFalse([key for key in rows[0] if "fcfa" in key])

    def test_migration_0040_attaches_past_cash_to_its_collector(self):
        import importlib

        from django.apps import apps

        booking = make_booking(self.c, seats=1)
        settle_booking_payment(booking, payment_method=self.cash, actor=self.agent)
        self.client.force_authenticate(self.other)
        self.client.post(f"/api/v1/parcels/{self.parcel().pk}/pay/", {"payment_method": self.cash.pk}, format="json")
        Transaction.objects.update(collected_by=None)
        importlib.import_module("apps.core.migrations.0040_backfill_collected_by").backfill(apps, None)
        self.assertEqual(Transaction.objects.get(ticket__isnull=False).collected_by, self.agent)
        self.assertEqual(Transaction.objects.get(parcel__isnull=False).collected_by, self.other)


class ConcurrentClosingTests(TransactionTestCase):
    """Une clôture pendant un encaissement : l'argent entre dans cette clôture ou dans la suivante, jamais dans aucune."""

    def setUp(self):
        self.c = build_operational_context()
        self.cash = PaymentMethod.objects.create(code="CASH", label="Espèces TEST", active=True)
        self.agent = User.objects.create_user(username="test-agent", password="secret", role=User.Role.COUNTER)

    def closed_during(self, collect, start_payment):
        """Encaisse dans une transaction gardée ouverte, clôture pendant ce temps, puis clôture encore."""
        recorded, finish, errors = threading.Event(), threading.Event(), []

        def pay():
            try:
                with transaction.atomic():
                    collect(start_payment)
                    recorded.set()
                    finish.wait(10)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
                recorded.set()
            finally:
                connection.close()

        def close():
            try:
                close_cash(agent=self.agent, declared=0, received_by=self.c["admin"])
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
            finally:
                connection.close()

        payer, closer = threading.Thread(target=pay), threading.Thread(target=close)
        payer.start()
        self.assertTrue(recorded.wait(10))
        closer.start()
        closer.join(1)  # sans verrou partagé, la clôture se termine ici sans voir l'encaissement
        finish.set()
        payer.join(10)
        closer.join(10)
        self.assertEqual(errors, [])
        close_cash(agent=self.agent, declared=0, received_by=self.c["admin"])
        return sum(CashHandover.objects.values_list("expected_fcfa", flat=True))

    def setup_first_closing(self):
        close_cash(agent=self.agent, declared=0, received_by=self.c["admin"])

    def test_ticket_cash(self):
        self.setup_first_closing()
        booking = make_booking(self.c, seats=1)
        total = self.closed_during(lambda target: settle_booking_payment(target, payment_method=self.cash, actor=self.agent), booking)
        self.assertEqual(total, 1000)

    def test_parcel_cash(self):
        from apps.core.parcel_payments import pay_in_cash

        self.setup_first_closing()
        parcel = Parcel.objects.create(
            sender_name="TEST", sender_phone="0", recipient_name="TEST", recipient_phone="0", origin=self.c["origin"],
            destination=self.c["destination"], description="TEST", amount=2000)
        total = self.closed_during(lambda target: pay_in_cash(target, payment_method=self.cash, actor=self.agent), parcel)
        self.assertEqual(total, 2000)

    def test_report_cash(self):
        from apps.core.ticket_reports import start_report

        self.setup_first_closing()
        settled = make_booking(self.c, seats=1)
        settle_booking_payment(settled, payment_method=self.cash, actor=self.c["admin"])
        ticket = settled.tickets.get()
        old = timezone.now() - timedelta(days=1)
        Trip.objects.filter(pk=ticket.trip_id).update(departure_at=old)
        new = Trip.objects.create(route=self.c["route"], vehicle=self.c["vehicle"], departure_at=timezone.now() + timedelta(days=2))
        generate_trip_seats(new)
        ticket = type(ticket).objects.get(pk=ticket.pk)
        controller = User.objects.create_user(username="test-ctrl", password="secret", role=User.Role.CONTROLLER)
        self.agent = controller
        self.setup_first_closing()
        total = self.closed_during(
            lambda target: start_report(target, user=controller, trip_id=new.pk, payment_method=self.cash, channel="CONTROLLER"), ticket)
        self.assertEqual(total, 1000)
