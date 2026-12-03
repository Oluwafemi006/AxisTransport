from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core import payments
from apps.core.models import Booking, PaymentAttempt, PaymentMethod, PaymentReceipt, Seat, SegmentFare, Ticket, Trip, User
from apps.core.services import generate_trip_seats, release_expired_holds

from .factories import build_operational_context
from .test_payment_security import FEDAPAY_SETTINGS, FETCH, fedapay_transaction

SALES = "/api/v1/staff/sales/"
CREATE = "apps.core.payments._fedapay_create_transaction"


@override_settings(**FEDAPAY_SETTINGS)
class StaffSaleTests(APITestCase):
    """Vente d'un billet par un agent depuis l'application staff (contrôleur à l'arrêt, guichet, admin)."""

    def setUp(self):
        self.context = build_operational_context()  # départ du jour
        self.trip = self.context["trip"]
        self.controller = self.context["controller"]
        self.counter = User.objects.create_user(username="guichet", password="secret", role=User.Role.COUNTER)
        self.cash = PaymentMethod.objects.create(code="especes", label="Espèces", active=True)
        self.fedapay = PaymentMethod.objects.create(code="FEDAPAY", label="FedaPay", active=True, fee_percentage=Decimal("1.8"))
        self.seat = self.trip.seats.order_by("number").first()
        self.client.force_authenticate(self.controller)

    def sell(self, key="vente-0001", method=None, seat=None, trip=None, **extra):
        return self.client.post(
            f"{SALES}sell/",
            {
                "idempotency_key": key,
                "trip": (trip or self.trip).pk,
                "seat": (seat or self.seat).pk,
                "passenger_name": "Awa Test",
                "passenger_phone": "90000000",
                "payment_method": (method or self.cash).pk,
                **extra,
            },
            format="json",
        )

    def sell_mobile_money(self, key="vente-mm-01", transaction_id=5001, **kwargs):
        with mock.patch(CREATE, return_value={"id": transaction_id, "payment_url": "https://paiement.exemple.test/x"}):
            return self.sell(key=key, method=self.fedapay, **kwargs)

    def tomorrow_trip(self):
        departure = self.trip.departure_at + timedelta(days=1)
        trip = Trip.objects.create(route=self.trip.route, vehicle=self.trip.vehicle, departure_at=departure)
        generate_trip_seats(trip)
        return trip

    # ── Espèces
    def test_controller_sells_for_cash_and_the_sale_is_auditable(self):
        response = self.sell()
        self.assertEqual(response.status_code, 201, response.data)
        ticket = Ticket.objects.get()
        self.assertEqual((ticket.status, ticket.amount, ticket.channel), (Ticket.Status.ISSUED, Decimal("1000.00"), Ticket.Channel.COUNTER))
        self.assertEqual(response.data["booking"]["tickets"][0]["reference"], ticket.reference)
        booking = Booking.objects.get()
        self.assertEqual((booking.status, booking.sold_by), (Booking.Status.CONFIRMED, self.controller))
        receipt = PaymentReceipt.objects.get()
        self.assertEqual((receipt.recorded_by, receipt.source, receipt.amount), (self.controller, PaymentReceipt.Source.COUNTER, Decimal("1000.00")))
        self.assertIsNotNone(receipt.created_at)
        self.seat.refresh_from_db()
        self.assertEqual(self.seat.status, Seat.Status.PAID)

    # ── Plusieurs billets dans une vente (décision d'Eddy, 03/12/2026)
    def test_several_tickets_with_the_buyer_name_or_their_own_one_payment(self):
        seats = list(self.trip.seats.order_by("number")[:3])
        response = self.sell(passengers=[{"seat": seats[0].pk}, {"seat": seats[1].pk, "full_name": "Kofi TEST"}, {"seat": seats[2].pk, "full_name": "  "}])
        self.assertEqual(response.status_code, 201, response.data)
        names = sorted(Ticket.objects.values_list("passenger_name", flat=True))
        self.assertEqual(names, ["Awa Test", "Awa Test", "Kofi TEST"])
        booking = Booking.objects.get()
        self.assertEqual(booking.amount, Decimal("3000.00"))
        # Un seul encaissement, pour le total.
        self.assertEqual(list(PaymentReceipt.objects.values_list("amount", flat=True)), [Decimal("3000.00")])
        self.assertEqual(len(response.data["booking"]["tickets"]), 3)

    def test_several_tickets_refused_when_a_seat_repeats_or_too_many(self):
        seat = self.trip.seats.order_by("number").first()
        self.assertEqual(self.sell(key="vente-0101", passengers=[{"seat": seat.pk}, {"seat": seat.pk}]).status_code, 400)
        self.assertEqual(self.sell(key="vente-0102", passengers=[{"seat": seat.pk}] * 9).status_code, 400)
        self.assertEqual(self.sell(key="vente-0103", passengers=[{"seat": "x"}]).status_code, 400)
        self.assertEqual(self.sell(key="vente-0104", passengers=["x"]).status_code, 400)
        self.assertFalse(Booking.objects.exists())

    def test_several_tickets_by_mobile_money_ask_for_the_total(self):
        seats = list(self.trip.seats.order_by("number")[:2])
        response = self.sell_mobile_money(passengers=[{"seat": seats[0].pk}, {"seat": seats[1].pk}])
        self.assertEqual(response.status_code, 201, response.data)
        booking = Booking.objects.get()
        self.assertEqual((booking.status, booking.amount, booking.tickets.count()), (Booking.Status.HELD, Decimal("2000.00"), 2))

    # ── Siège facultatif : attribué par le serveur (décision d'Eddy, 03/12/2026)
    def test_seat_is_optional_and_assigned_automatically(self):
        response = self.client.post(f"{SALES}sell/", {
            "idempotency_key": "vente-0401", "trip": self.trip.pk, "passenger_name": "Awa Test",
            "passenger_phone": "90000000", "payment_method": self.cash.pk,
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        ticket = Ticket.objects.get()
        self.assertIsNotNone(ticket.seat_id)
        self.assertEqual(ticket.seat.status, Seat.Status.PAID)

    def test_several_tickets_without_seats_get_different_free_seats(self):
        chosen = self.trip.seats.order_by("number")[2]
        response = self.sell(key="vente-0402", passengers=[{}, {"full_name": "Kofi TEST"}, {"seat": chosen.pk}])
        self.assertEqual(response.status_code, 201, response.data)
        seats = list(Ticket.objects.values_list("seat_id", flat=True))
        self.assertEqual(len(seats), 3)
        self.assertEqual(len(set(seats)), 3)
        self.assertIn(chosen.pk, seats)

    # ── Lieu d'embarquement tapé par l'agent
    def test_typed_boarding_place_is_added_once_and_reused(self):
        from apps.core.models import BoardingPoint

        first = self.sell(key="vente-0201", boarding_point_name="  Gare   TEST ")
        self.assertEqual(first.status_code, 201, first.data)
        point = BoardingPoint.objects.get()
        self.assertEqual((point.name, point.location, point.active), ("Gare TEST", self.trip.route.origin, True))
        other = self.trip.seats.order_by("number")[1]
        second = self.sell(key="vente-0202", seat=other, boarding_point_name="gare test")
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(BoardingPoint.objects.count(), 1)
        self.assertEqual(set(Booking.objects.values_list("boarding_point", flat=True)), {point.pk})

    def test_typed_place_disabled_by_admin_or_too_short_is_refused(self):
        from apps.core.models import BoardingPoint

        BoardingPoint.objects.create(location=self.trip.route.origin, name="Ancienne gare TEST", active=False)
        self.assertEqual(self.sell(key="vente-0301", boarding_point_name="ancienne gare test").status_code, 400)
        self.assertEqual(self.sell(key="vente-0302", boarding_point_name="x").status_code, 400)
        self.assertFalse(Booking.objects.exists())

    def test_same_key_replayed_never_sells_twice(self):
        first, second = self.sell(), self.sell()
        self.assertEqual((first.status_code, second.status_code), (201, 200))
        self.assertEqual((first.data["created"], second.data["created"]), (True, False))
        self.assertEqual(first.data["booking"]["id"], second.data["booking"]["id"])
        self.assertEqual((Booking.objects.count(), Ticket.objects.count(), PaymentReceipt.objects.count()), (1, 1, 1))

    def test_missing_or_invalid_key_is_refused(self):
        for key in ("", "court", "avec espace 123"):
            self.assertEqual(self.sell(key=key).status_code, 400, key)
        self.assertEqual(Booking.objects.count(), 0)

    # ── Qui peut vendre
    def test_other_roles_cannot_sell_whatever_the_app_shows(self):
        self.client.force_authenticate(self.context["client"])
        self.assertEqual(self.sell().status_code, 403)
        self.assertEqual(self.client.get(f"{SALES}options/").status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.sell().status_code, 401)
        self.assertEqual(Booking.objects.count(), 0)

    def test_counter_and_admin_can_also_sell(self):
        # Départ de demain : le guichet et l'admin ne vendent que des départs à venir, quelle que soit l'heure du test.
        trip = self.tomorrow_trip()
        for index, user in enumerate((self.counter, self.context["admin"])):
            self.client.force_authenticate(user)
            seat = trip.seats.order_by("number")[index]
            self.assertEqual(self.sell(key=f"vente-agent-{index}", trip=trip, seat=seat).status_code, 201)

    # ── Ce que le contrôleur ne peut pas forcer
    def test_controller_also_sells_upcoming_departures(self):
        # Décision d'Eddy (03/12/2026) : le contrôleur vend aussi à l'avance, comme le guichet.
        trip = self.tomorrow_trip()
        response = self.sell(trip=trip, seat=trip.seats.first())
        self.assertEqual(response.status_code, 201, response.data)
        self.client.force_authenticate(self.counter)
        self.assertEqual(self.sell(key="vente-guichet-1", trip=trip, seat=trip.seats.order_by("number")[1]).status_code, 201)

    def test_no_fare_means_no_sale_and_no_fallback_price(self):
        SegmentFare.objects.all().delete()  # le prix vient de la grille par tronçon
        self.assertEqual(self.sell().status_code, 400)
        self.assertEqual(Booking.objects.count(), 0)
        (trip,) = self.client.get(f"{SALES}options/").json()["trips"]
        self.assertEqual(trip["quotes"], [])

    def test_taken_seat_and_closed_trip_are_refused(self):
        self.sell()
        self.assertEqual(self.sell(key="vente-0002").status_code, 400)  # même siège, autre vente
        Trip.objects.filter(pk=self.trip.pk).update(status=Trip.Status.CANCELLED)
        other = self.trip.seats.order_by("number")[1]
        self.assertEqual(self.sell(key="vente-0003", seat=other).status_code, 400)
        self.assertEqual(Ticket.objects.count(), 1)

    def test_seat_of_another_trip_is_refused(self):
        trip = self.tomorrow_trip()
        self.assertEqual(self.sell(seat=trip.seats.first()).status_code, 400)
        self.assertEqual(Booking.objects.count(), 0)

    # ── Ce que l'application affiche avant la vente
    def test_options_list_today_departures_with_server_amounts(self):
        # Application publiée : départs du jour et prochain jour de départ ; « all=1 » : tous les départs à venir.
        tomorrow = self.tomorrow_trip()
        trips = self.client.get(f"{SALES}options/").json()["trips"]
        self.assertEqual([item["id"] for item in trips], [self.trip.pk, tomorrow.pk])
        self.assertEqual(trips[0]["available_seats"], 4)
        quotes = {item["code"]: item for item in trips[0]["quotes"]}
        self.assertEqual((Decimal(str(quotes["especes"]["total"])), quotes["especes"]["online"]), (Decimal("1000"), False))
        self.assertEqual((Decimal(str(quotes["FEDAPAY"]["total"])), quotes["FEDAPAY"]["online"]), (Decimal("1018"), True))

    # ── Mobile Money
    def test_mobile_money_holds_the_seat_and_issues_only_after_server_check(self):
        response = self.sell_mobile_money()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["checkout"]["payment_url"], "https://paiement.exemple.test/x")
        self.assertEqual(Decimal(str(response.data["checkout"]["total"])), Decimal("1018"))
        booking = Booking.objects.get()
        self.assertEqual(booking.status, Booking.Status.HELD)
        self.assertEqual(Ticket.objects.get().status, Ticket.Status.HELD)
        self.assertEqual(PaymentReceipt.objects.count(), 0)
        self.assertEqual(PaymentAttempt.objects.get().booking, booking)

        verify = f"{SALES}{booking.pk}/verify/"
        body = {"payment_method": self.fedapay.pk, "external_reference": "5001"}
        # Paiement pas encore fait : aucun billet, l'état « en attente » est transmis.
        with mock.patch(FETCH, return_value=fedapay_transaction(booking, transaction_id="5001", amount=1018, status="pending")):
            pending = self.client.post(verify, body, format="json")
        self.assertEqual(pending.status_code, 400)
        self.assertEqual(str(pending.data["payment_status"]), "pending")
        self.assertEqual(Ticket.objects.get().status, Ticket.Status.HELD)

        with mock.patch(FETCH, return_value=fedapay_transaction(booking, transaction_id="5001", amount=1018)):
            paid = self.client.post(verify, body, format="json")
        self.assertEqual(paid.status_code, 200, paid.data)
        self.assertEqual(Ticket.objects.get().status, Ticket.Status.ISSUED)
        receipt = PaymentReceipt.objects.get()
        self.assertEqual((receipt.recorded_by, receipt.amount, receipt.provider), (self.controller, Decimal("1018.00"), "FEDAPAY"))

    def test_unpaid_mobile_money_sale_expires_and_frees_the_seat(self):
        self.sell_mobile_money()
        Ticket.objects.update(reservation_expires_at=timezone.now() - timedelta(minutes=1))
        Booking.objects.update(reservation_expires_at=timezone.now() - timedelta(minutes=1))
        release_expired_holds()
        self.seat.refresh_from_db()
        self.assertEqual(self.seat.status, Seat.Status.AVAILABLE)
        booking = Booking.objects.get()
        self.assertEqual(self.client.get(f"{SALES}{booking.pk}/").json()["booking"]["status"], Booking.Status.EXPIRED)
        self.assertEqual(Ticket.objects.filter(status=Ticket.Status.ISSUED).count(), 0)

    def test_payment_start_failure_keeps_the_seat_and_retry_reuses_the_sale(self):
        with mock.patch(CREATE, side_effect=payments.ProviderUnavailable("Le service Mobile Money est momentanément injoignable. Réessayez dans un instant.")):
            failed = self.sell(key="vente-mm-02", method=self.fedapay)
        self.assertEqual(failed.status_code, 201, failed.data)
        self.assertIsNone(failed.data["checkout"])
        self.assertIn("Mobile Money", failed.data["payment_error"])
        self.assertNotIn("FedaPay", failed.data["payment_error"])
        self.assertEqual(Booking.objects.get().status, Booking.Status.HELD)

        retry = self.sell_mobile_money(key="vente-mm-02")
        self.assertEqual(retry.status_code, 200, retry.data)
        self.assertTrue(retry.data["checkout"]["payment_url"])
        self.assertEqual(Booking.objects.count(), 1)
        self.assertEqual(Ticket.objects.count(), 1)

    def test_agent_cancels_an_unpaid_sale_and_frees_the_seat(self):
        self.sell_mobile_money()
        booking = Booking.objects.get()
        response = self.client.post(f"{SALES}{booking.pk}/cancel/")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["cancelled"])
        self.seat.refresh_from_db()
        self.assertEqual(self.seat.status, Seat.Status.AVAILABLE)
        self.assertEqual(PaymentAttempt.objects.get().outcome, PaymentAttempt.Outcome.CANCELLED)

    def test_paid_sale_cannot_be_cancelled(self):
        self.sell()
        booking = Booking.objects.get()
        self.assertEqual(self.client.post(f"{SALES}{booking.pk}/cancel/").status_code, 400)
        self.assertEqual(Ticket.objects.get().status, Ticket.Status.ISSUED)

    def test_another_agent_cannot_touch_the_sale_but_admin_can_see_it(self):
        self.sell_mobile_money()
        booking = Booking.objects.get()
        other = User.objects.create_user(username="controleur2", password="secret", role=User.Role.CONTROLLER)
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(f"{SALES}{booking.pk}/").status_code, 403)
        self.assertEqual(self.client.post(f"{SALES}{booking.pk}/cancel/").status_code, 403)
        self.assertEqual(
            self.client.post(f"{SALES}{booking.pk}/verify/", {"payment_method": self.fedapay.pk, "external_reference": "5001"}, format="json").status_code, 403
        )
        self.client.force_authenticate(self.context["admin"])
        self.assertEqual(self.client.get(f"{SALES}{booking.pk}/").status_code, 200)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.HELD)

    def test_client_bookings_are_not_reachable_through_the_sale_surface(self):
        from apps.core.services import reserve_booking

        own, _ = reserve_booking(trip=self.trip, customer=self.context["client"], passengers=[{"full_name": "Client", "seat": self.seat}])
        self.assertEqual(self.client.get(f"{SALES}{own.pk}/").status_code, 404)
        self.assertEqual(self.client.post(f"{SALES}{own.pk}/cancel/").status_code, 404)
