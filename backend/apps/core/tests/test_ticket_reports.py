"""Report payant d'un billet raté : quand, qui, combien, une seule fois, jamais sans paiement."""
import json
from datetime import datetime, time, timedelta
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.cash_closing import expected_between
from apps.core.models import (
    ClientNotification, PaymentAttempt, PaymentIncident, PaymentMethod, Seat, SystemSetting, Ticket, TicketReport, Trip, User,
)
from apps.core.payments import reconcile_pending_payments, settle_booking_payment
from apps.core.services import generate_trip_seats, release_expired_holds, reserve_booking, validate_ticket

from .factories import build_operational_context
from .test_payment_security import FEDAPAY_SETTINGS, FETCH, WEBHOOK_URL, signed_headers, webhook_body

CREATE = "apps.core.payments._fedapay_create_transaction"


@override_settings(**FEDAPAY_SETTINGS, AXIS_ONLINE_CUTOFF_DEFAULT="06:00")
class TicketReportTests(APITestCase):
    def setUp(self):
        self.c = build_operational_context()
        self.cash = PaymentMethod.objects.create(code="CASH", label="Espèces TEST", active=True)
        self.momo = PaymentMethod.objects.create(code="FEDAPAY", label="Mobile Money", active=True)
        # Voyage du 10/03/2027 à 07:00 (heure du Bénin).
        self.trip = self.make_trip(10)
        booking, _ = reserve_booking(trip=self.trip, passengers=[{"full_name": "TEST"}], customer=self.c["client"])
        settle_booking_payment(booking, payment_method=self.cash, actor=self.c["admin"])
        self.ticket = booking.tickets.get()
        self.counter = User.objects.create_user(username="test-counter", password="secret", role="COUNTER")

    def make_trip(self, day, hour=7):
        trip = Trip.objects.create(route=self.c["route"], vehicle=self.c["vehicle"], departure_at=self.at_time(day, hour))
        generate_trip_seats(trip)
        return trip

    @staticmethod
    def at_time(day, hour=12, minute=0):
        return timezone.make_aware(datetime(2027, 3, 1, hour, minute)) + timedelta(days=day - 1)

    def at(self, day, hour=12, minute=0):
        return mock.patch("django.utils.timezone.now", return_value=self.at_time(day, hour, minute))

    def scan(self, trip=None):
        return validate_ticket(qr_token=self.ticket.qr_token, controller=self.c["controller"], expected_trip=trip)

    def staff(self, trip, *, user=None, method=None, **extra):
        self.client.force_authenticate(user or self.c["controller"])
        return self.client.post("/api/v1/staff/reports/", {
            "ticket": self.ticket.reference, "trip": trip.pk, "payment_method": (method or self.cash).pk, **extra}, format="json")

    def online(self, trip, transaction_id="5001", **extra):
        self.client.force_authenticate(self.c["client"])
        with mock.patch(CREATE, return_value={"id": int(transaction_id), "payment_url": "https://test.invalid/pay"}) as create:
            response = self.client.post("/api/v1/client/reports/", {
                "ticket": self.ticket.pk, "trip": trip.pk, "payment_method": self.momo.pk, **extra}, format="json")
        self.created_payload = create.call_args.args[0] if create.called else None
        self.create_calls = create.call_count
        return response

    def paid(self, report, transaction_id="5001", amount=1000, status="approved"):
        return {"id": int(transaction_id), "status": status, "amount": amount, "currency": {"iso": "XOF"},
                "custom_metadata": {"report_id": report.pk}}

    def webhook(self, report, transaction_id="5001", **kwargs):
        # Le contrôle d'horodatage du webhook lit l'horloge réelle : elle n'est pas figée par ces tests.
        body = webhook_body(transaction_id)
        with mock.patch(FETCH, return_value=self.paid(report, transaction_id, **kwargs)):
            return self.client.post(WEBHOOK_URL, data=body, content_type="application/json", **signed_headers(body))

    # ── Quand un billet est-il raté ? ──
    def test_not_missed_at_departure_nor_until_midnight(self):
        for hour, minute in ((7, 0), (12, 0), (23, 59)):
            with self.at(10, hour, minute):
                self.assertIsNone(self.state())
        with self.at(10, 9):
            self.assertEqual(self.scan(self.trip)[0].status, Ticket.Status.CHECKED)

    def state(self):
        from apps.core.ticket_reports import report_state

        return report_state(Ticket.objects.select_related("trip").get(pk=self.ticket.pk))

    def test_missed_at_local_midnight_or_at_confirmed_arrival(self):
        with self.at(11, 0, 1):  # 23:01 UTC la veille : déjà le lendemain au Bénin
            self.assertEqual(self.state()["message"], "Voyage raté, report à faire")
        Trip.objects.filter(pk=self.trip.pk).update(status=Trip.Status.COMPLETED)
        with self.at(10, 16):
            self.assertTrue(self.state()["can_report"])
            with self.assertRaises(ValidationError):
                self.scan()

    def test_scanned_cancelled_or_cancelled_trip_is_never_missed(self):
        for status in ("CHECKED", "CANCELLED", "REFUNDED"):
            Ticket.objects.filter(pk=self.ticket.pk).update(status=status)
            with self.at(12):
                self.assertIsNone(self.state())
        Ticket.objects.filter(pk=self.ticket.pk).update(status="ISSUED")
        Trip.objects.filter(pk=self.trip.pk).update(status="CANCELLED")
        with self.at(12):
            self.assertIsNone(self.state())
            with self.assertRaises(ValidationError):
                self.scan()

    def test_scan_of_a_missed_ticket_offers_the_report_and_never_accepts(self):
        target = self.make_trip(12)
        self.client.force_authenticate(self.c["controller"])
        for days in (None, 0, 15, 365):
            if days is not None:
                SystemSetting.objects.update_or_create(key="ticket_report_days", defaults={"value": days})
            with self.at(12, 8):
                response = self.client.post("/api/v1/staff/tickets/validate/", {
                    "qr_token": str(self.ticket.qr_token), "expected_trip_id": target.pk}, format="json")
            self.assertEqual(response.status_code, 400)
            if days != 0:
                self.assertEqual((response.data["code"], response.data["error"], response.data["fee_fcfa"]),
                                 ("report_required", "Voyage raté, report à faire", 1000))
            else:
                self.assertEqual((response.data["code"], response.data["error"]), ("ticket_expired", "Billet expiré"))
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.Status.ISSUED)

    def test_validity_is_fourteen_days_from_the_travel_date(self):
        # 14 jours depuis le 13/12/2026 (15 avant) : dernier jour valable = jour du voyage + 14.
        last, late = self.make_trip(24), self.make_trip(25)
        with self.at(24, 6):
            self.assertTrue(self.state()["can_report"])
            self.assertEqual(self.staff(late).status_code, 400)
            self.assertEqual(self.staff(last).status_code, 201)
        with self.at(25, 6):
            TicketReport.objects.all().delete()
            Ticket.objects.filter(pk=self.ticket.pk).update(trip=self.trip)
            self.assertEqual(self.state()["message"], "Billet expiré")
            response = self.staff(late)
            self.assertEqual((response.status_code, response.data["code"]), (400, "ticket_expired"))

    # ── Espèces ──
    def test_controller_cash_report_moves_the_ticket_and_is_traced(self):
        target = self.make_trip(12)
        with self.at(12, 8):
            response = self.staff(target)
            self.assertEqual((response.status_code, response.data["status"]), (201, "DONE"), response.data)
            self.ticket.refresh_from_db()
            self.assertEqual(self.ticket.trip, target)
            self.assertEqual(self.ticket.seat.status, Seat.Status.PAID)
            report = TicketReport.objects.get()
            self.assertEqual(
                (report.actor, report.channel, report.cash, report.amount, report.payment_method),
                (self.c["controller"], "CONTROLLER", True, 1000, self.cash))
            self.assertEqual((report.old_departure_at, report.new_departure_at), (self.trip.departure_at, target.departure_at))
            self.assertTrue(report.old_seat and report.new_seat)
            self.assertIn("Report (1000 FCFA", self.ticket.status_history.first().note + self.ticket.status_history.last().note)
            self.assertEqual(self.scan(target)[0].status, Ticket.Status.CHECKED)

    def test_cash_fee_is_added_to_the_cash_to_hand_over(self):
        target = self.make_trip(12)
        with self.at(12, 8):
            self.staff(target)
            self.client.force_authenticate(self.c["controller"])
            summary = self.client.get("/api/v1/staff/sales/summary/").json()
        self.assertEqual((summary["cash_fcfa"], summary["report_cash_fcfa"], summary["sold_tickets"]), (1000, 1000, 0))
        self.assertEqual(expected_between(self.c["controller"], self.at_time(12, 7), self.at_time(12, 9)), 1000)
        self.assertEqual(expected_between(self.counter, self.at_time(12, 7), self.at_time(12, 9)), 0)

    def test_admin_can_report_counter_and_client_cannot_take_cash(self):
        target = self.make_trip(12)
        with self.at(12, 8):
            self.assertEqual(self.staff(target, user=self.counter).status_code, 403)
            self.assertEqual(self.staff(target, user=self.c["client"]).status_code, 403)
            self.client.force_authenticate(self.c["client"])
            refused = self.client.post("/api/v1/client/reports/", {
                "ticket": self.ticket.pk, "trip": target.pk, "payment_method": self.cash.pk}, format="json")
            self.assertEqual(refused.status_code, 400)
            self.assertEqual(self.staff(target, user=self.c["admin"]).status_code, 201)
        self.assertEqual(TicketReport.objects.get().channel, "ADMIN")

    def test_second_report_is_refused_unless_the_setting_allows_it(self):
        first, second = self.make_trip(12), self.make_trip(14)
        with self.at(11, 8):
            self.assertEqual(self.staff(first).status_code, 201)
        with self.at(13, 8):
            response = self.staff(second)
            self.assertEqual((response.status_code, response.data["code"]), (400, "report_limit"))
            SystemSetting.objects.create(key="max_reports", value=2)
            self.assertEqual(self.staff(second).status_code, 201)

    def test_validity_does_not_restart_after_a_report(self):
        SystemSetting.objects.create(key="max_reports", value=5)
        first, late = self.make_trip(20), self.make_trip(25)
        with self.at(11, 8):
            self.staff(first)
        with self.at(21, 8):
            self.assertEqual(self.state()["valid_until"], "2027-03-24")  # 14 jours, pas de remise à zéro
            self.assertEqual(self.staff(late).status_code, 400)

    def test_other_route_same_trip_or_cancelled_trip_is_refused(self):
        from apps.core.models import Route

        other = Trip.objects.create(
            route=Route.objects.create(origin=self.c["destination"], destination=self.c["origin"]),
            vehicle=self.c["vehicle"], departure_at=self.at_time(12, 7))
        generate_trip_seats(other)
        cancelled = self.make_trip(13)
        Trip.objects.filter(pk=cancelled.pk).update(status="CANCELLED")
        with self.at(11, 8):
            for trip in (other, cancelled, self.trip):
                self.assertEqual(self.staff(trip).status_code, 400)
        self.assertFalse(TicketReport.objects.exists())

    def test_not_missed_ticket_cannot_be_reported(self):
        target = self.make_trip(12)
        with self.at(10, 8):
            self.assertEqual(self.staff(target).data["code"], "report_not_missed")

    # ── Places ──
    def test_full_trip_only_the_controller_may_use_a_reserved_seat(self):
        self.c["vehicle"].controller_seats = 1
        self.c["vehicle"].save()
        target = self.make_trip(12)
        target.seats.exclude(number="1").update(status="PAID")
        with self.at(12, 8):
            for user in (self.c["controller"], self.c["admin"]):
                response = self.staff(target, user=user)
                self.assertEqual((response.status_code, response.data["code"]), (400, "trip_full"))
            reserved = target.seats.get(number="1")
            self.assertEqual(self.staff(target, user=self.c["admin"], seat=reserved.pk).data["code"], "seat_reserved")
            options = self.client_options(self.c["admin"])
            self.assertEqual(options["trips"][0]["controller_seats"], [])
            options = self.client_options(self.c["controller"])
            self.assertEqual((options["trips"][0]["available_seats"], options["trips"][0]["controller_seats"][0]["number"]), (0, "1"))
            self.assertEqual(self.staff(target, seat=reserved.pk).status_code, 201)
        self.assertEqual(self.online_full_code(target), "report_not_missed")

    def online_full_code(self, target):
        with self.at(12, 5):
            return self.online(target).data["code"]

    def client_options(self, user):
        self.client.force_authenticate(user)
        return self.client.get("/api/v1/staff/reports/options/", {"ticket": self.ticket.reference}).json()

    # ── Mobile Money ──
    def test_staff_mobile_money_needs_the_client_phone(self):
        target = self.make_trip(12)
        with self.at(12, 8), mock.patch(CREATE, return_value={"id": 5001, "payment_url": "https://test.invalid/pay"}):
            self.assertEqual(self.staff(target, method=self.momo).status_code, 400)
            response = self.staff(target, method=self.momo, payer_phone="90000099")
            self.assertEqual((response.status_code, response.data["status"]), (201, "PENDING"))
        self.assertEqual(TicketReport.objects.get().payer_phone, "90000099")

    def test_client_pays_online_and_nothing_moves_before_payment(self):
        target = self.make_trip(12)
        with self.at(11, 8):
            response = self.online(target)
            self.assertEqual((response.status_code, response.data["status"]), (201, "PENDING"), response.data)
            report = TicketReport.objects.get()
            self.assertEqual((self.created_payload["amount"], self.created_payload["custom_metadata"]), (1000, {"report_id": report.pk}))
            self.assertNotIn("customer", self.created_payload)
            self.ticket.refresh_from_db()
            self.assertEqual(self.ticket.trip, self.trip)
            with mock.patch(FETCH, return_value=self.paid(report)):
                done = self.client.post(f"/api/v1/client/reports/{report.pk}/verify/")
        self.assertEqual((done.status_code, done.data["status"]), (200, "DONE"), done.data)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.trip, target)
        report.refresh_from_db()
        self.assertFalse(report.cash)

    def test_double_webhook_applies_once(self):
        target = self.make_trip(12)
        with self.at(11, 8):
            self.online(target)
            report = TicketReport.objects.get()
            with mock.patch("apps.core.ticket_reports._apply", wraps=__import__("apps.core.ticket_reports", fromlist=["_apply"])._apply) as apply:
                first, second = self.webhook(report), self.webhook(report)
                self.assertEqual(apply.call_count, 1)
            self.assertEqual((first.status_code, first.data["already_processed"]), (200, False), first.data)
            self.assertEqual((second.status_code, second.data["already_processed"]), (200, True))
            # Puis retour du client et rattrapage : toujours un seul report.
            self.client.force_authenticate(self.c["client"])
            self.client.post(f"/api/v1/client/reports/{report.pk}/verify/")
            with mock.patch(FETCH, return_value=self.paid(report)):
                reconcile_pending_payments()
        self.assertEqual(TicketReport.objects.filter(status="DONE").count(), 1)
        self.assertFalse(PaymentIncident.objects.exists())
        self.assertEqual(self.ticket.status_history.filter(note__startswith="Report").count(), 1)

    def test_reconciliation_catches_a_lost_webhook(self):
        target = self.make_trip(12)
        with self.at(11, 8):
            self.online(target)
            report = TicketReport.objects.get()
        with self.at(11, 8, 2), mock.patch(FETCH, return_value=self.paid(report)):
            counts = reconcile_pending_payments()
        self.assertEqual((counts["settled"], counts["anomalies"]), (1, 0))
        self.assertEqual(PaymentAttempt.objects.get(external_id="5001").outcome, "SETTLED")

    def test_wrong_amount_or_other_report_is_refused_and_recorded(self):
        target = self.make_trip(12)
        with self.at(11, 8):
            self.online(target)
            report = TicketReport.objects.get()
            self.webhook(report, amount=500)
            self.webhook(report, transaction_id="9999")
        report.refresh_from_db()
        self.assertEqual(report.status, "PENDING")
        self.assertEqual(PaymentIncident.objects.count(), 2)

    def test_same_key_reuses_the_same_payment(self):
        target = self.make_trip(12)
        with self.at(11, 8):
            first = self.online(target, idempotency_key="test-report-key")
            again = self.online(target, transaction_id="5002", idempotency_key="test-report-key")
        self.assertEqual((again.data["id"], self.create_calls), (first.data["id"], 0))
        self.assertEqual(TicketReport.objects.count(), 1)

    def test_second_pending_report_is_refused(self):
        target = self.make_trip(12)
        with self.at(11, 8):
            self.online(target)
            self.assertEqual(self.online(target, transaction_id="5002").data["code"], "report_pending")

    def test_unpaid_report_frees_the_seat_and_late_payment_recovers_it(self):
        target = self.make_trip(12)
        with self.at(11, 8):
            self.online(target)
            report = TicketReport.objects.get()
            self.assertEqual(target.seats.filter(status="HELD").count(), 1)
        with self.at(11, 9):
            release_expired_holds()
            report.refresh_from_db()
            self.assertEqual((report.status, target.seats.filter(status="HELD").count()), ("EXPIRED", 0))
            self.webhook(report)
        report.refresh_from_db()
        self.ticket.refresh_from_db()
        self.assertEqual((report.status, self.ticket.trip), ("DONE", target))

    def test_late_payment_on_a_full_trip_is_kept_for_refund(self):
        target = self.make_trip(12)
        with self.at(11, 8):
            self.online(target)
            report = TicketReport.objects.get()
        with self.at(11, 9):
            release_expired_holds()
            target.seats.update(status="PAID")
            response = self.webhook(report)
            self.assertEqual(response.data["status"], "REFUND_DUE")
            self.assertTrue(self.webhook(report).data["already_processed"])
        report.refresh_from_db()
        self.ticket.refresh_from_db()
        self.assertEqual((report.status, self.ticket.trip), ("REFUND_DUE", self.trip))
        self.assertEqual(PaymentIncident.objects.count(), 1)

    def test_payment_after_a_cash_report_never_applies_twice(self):
        target = self.make_trip(12)
        with self.at(11, 8):
            self.online(target)
            report = TicketReport.objects.get()
        with self.at(11, 9):
            self.assertEqual(self.staff(target).status_code, 201)
            self.webhook(report)
        report.refresh_from_db()
        self.assertEqual(report.status, "REFUND_DUE")
        self.assertEqual(TicketReport.objects.filter(status="DONE").count(), 1)

    def test_client_cannot_touch_another_clients_ticket(self):
        other = User.objects.create_user(username="test-autre", password="secret", role="CLIENT")
        target = self.make_trip(12)
        with self.at(11, 8):
            self.online(target)
            report = TicketReport.objects.get()
            self.client.force_authenticate(other)
            self.assertEqual(self.client.get("/api/v1/client/reports/options/", {"ticket": self.ticket.pk}).status_code, 404)
            self.assertEqual(self.client.post(f"/api/v1/client/reports/{report.pk}/verify/").status_code, 404)

    def test_client_online_respects_the_cutoff_on_travel_day(self):
        target = self.make_trip(12)
        with self.at(12, 5, 59):
            self.assertEqual(self.online(target).status_code, 201)
        TicketReport.objects.all().delete()
        with self.at(12, 6):
            self.assertEqual(self.online(target, transaction_id="5002").status_code, 400)

    # ── Notifications ──
    def test_one_notification_when_the_trip_is_missed(self):
        self.client.force_authenticate(self.c["client"])
        url = "/api/v1/client/notifications/"
        with self.at(10, 23):
            self.assertEqual(self.client.get(url).json(), [])
        with self.at(11, 8):
            rows = self.client.get(url).json()
            self.assertEqual(len(rows), 1)
            self.assertIn("Voyage raté", rows[0]["text"])
            self.client.post(f"{url}{rows[0]['id']}/read/")
            again = self.client.get(url).json()
        self.assertEqual([row["read"] for row in again], [True])
        self.assertEqual(ClientNotification.objects.count(), 1)
