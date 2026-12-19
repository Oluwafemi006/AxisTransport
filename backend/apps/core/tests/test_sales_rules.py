"""Règles de vente : deux prix, trajets réservables en ligne, montée en cours de ligne, places, contact d'urgence."""
from datetime import datetime, timedelta
from io import StringIO
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.axis import AXIS_FARES, AXIS_STOPS, axis_routes, set_line_stops, set_route_stops
from apps.core.models import (
    Booking, BoardingPoint, LineStop, Location, PaymentMethod, SaleTermsAcceptance, Seat, SegmentFare, SegmentFareChange, SystemSetting, Ticket, Trip, User, Vehicle,
)
from apps.core.sales_rules import FULL_MESSAGE, TERMS_VERSIONS, ordinary_remaining
from apps.core.services import generate_trip_seats, recover_expired_booking_seats, release_expired_holds, reserve_booking

URL = "/api/v1/client/bookings/"


def local(day, hour, minute=0, second=0):
    return timezone.make_aware(datetime(2027, 3, day, hour, minute, second))


@override_settings(AXIS_ONLINE_CUTOFF_DEFAULT="06:00", AXIS_EMERGENCY_CONTACT_DEFAULT=True, AXIS_TERMS_REQUIRED_DEFAULT=True)
class SalesRulesTests(APITestCase):
    def setUp(self):
        for name in AXIS_STOPS:
            Location.objects.get_or_create(name=name)
        self.places = {name: Location.objects.get(name=name) for name in AXIS_STOPS}
        LineStop.objects.all().delete() if not SegmentFare.objects.exists() else None
        set_line_stops(AXIS_STOPS)
        self.forward, self.backward = axis_routes()
        set_route_stops(self.forward, AXIS_STOPS)
        set_route_stops(self.backward, AXIS_STOPS[::-1])
        stops = {stop.location.name: stop for stop in LineStop.objects.select_related("location")}
        for (a, b), amount in AXIS_FARES.items():
            full = (a, b) == ("Parakou", "Cotonou")
            SegmentFare.objects.update_or_create(
                start=stops[a], end=stops[b],
                defaults={"amount": 6500 if full else amount, "same_day_amount": 7000 if full else None, "active": True,
                          "online_forward": full or (a, b) == ("Parakou", "Bohicon"), "online_backward": full},
            )
        SystemSetting.objects.update_or_create(key="ticket_hold_minutes", defaults={"value": 10})
        SystemSetting.objects.create(key="online_intermediate_enabled", value=True)
        self.vehicle = Vehicle.objects.create(category="BUS", name="Bus TEST", capacity=45, controller_seats=4, sellable_seats=40)
        self.out = Trip.objects.create(route=self.forward, vehicle=self.vehicle, departure_at=local(10, 7))
        self.back = Trip.objects.create(route=self.backward, vehicle=self.vehicle, departure_at=local(11, 7))
        generate_trip_seats(self.out)
        generate_trip_seats(self.back)
        self.cash = PaymentMethod.objects.create(code="CASH", label="Espèces TEST", active=True)
        self.staff = {
            role: User.objects.create_user(username=f"test-{role}", password="secret", role=role)
            for role in ("COUNTER", "CONTROLLER", "ADMIN", "CLIENT")
        }

    def at(self, moment):
        return mock.patch("django.utils.timezone.now", return_value=moment)

    def book(self, a, b, trip=None, passengers=1, **extra):
        data = {"trip": (trip or self.out).pk, "origin": str(self.places[a].pk), "destination": str(self.places[b].pk),
                "contact_phone": "90000099", "emergency_contact": "90000098", "terms_version": TERMS_VERSIONS[-1],
                "passengers": [{"full_name": "Passager TEST"}] * passengers, **extra}
        return self.client.post(URL, data, format="json")

    def sell(self, role, a, b, seat, trip=None, **extra):
        self.client.force_authenticate(self.staff[role])
        response = self.client.post("/api/v1/staff/sales/sell/", {
            "idempotency_key": f"test-key-{Booking.objects.count():08d}", "payment_method": self.cash.pk,
            "trip": (trip or self.out).pk, "seat": seat.pk, "passenger_name": "Passager TEST",
            "origin": self.places[a].pk, "destination": self.places[b].pk, "emergency_contact": "90000098", **extra,
        }, format="json")
        self.client.force_authenticate(None)
        return response

    def seat(self, number, trip=None):
        return (trip or self.out).seats.get(number=str(number))

    # ── Prix ──
    def test_price_changes_at_local_midnight_not_utc(self):
        with self.at(local(9, 23, 59, 59)):
            response = self.book("Parakou", "Cotonou")
            self.assertEqual((response.status_code, Booking.objects.get().amount), (201, 6500), response.data)
        # 00:00:01 au Bénin = 23:00:01 la veille en UTC : c'est déjà le jour du voyage.
        with self.at(local(10, 0, 0, 1)):
            response = self.book("Parakou", "Cotonou")
            self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Booking.objects.latest("pk").amount, 7000)

    def test_empty_same_day_price_falls_back_to_base(self):
        with self.at(local(10, 5)):
            self.assertEqual(self.book("Parakou", "Bohicon").status_code, 201)
        self.assertEqual(Booking.objects.get().amount, 6000)

    def test_quote_shown_equals_amount_charged(self):
        method = PaymentMethod.objects.create(code="FEDAPAY", label="Mobile Money", active=True)
        for moment in (local(9, 12), local(10, 5)):
            with self.at(moment):
                for a, b in (("Parakou", "Cotonou"), ("Parakou", "Bohicon")):
                    quotes = self.client.get(
                        f"/api/v1/client/trips/{self.out.pk}/payment-quotes/",
                        {"origin": self.places[a].pk, "destination": self.places[b].pk},
                    ).json()
                    shown = next(q for q in quotes if q["payment_method"] == method.pk)["total"]
                    response = self.book(a, b)
                    self.assertEqual(float(shown), float(response.data["amount"]))

    def test_stale_displayed_price_is_refused(self):
        with self.at(local(10, 0, 1)):
            response = self.book("Parakou", "Cotonou", expected_amount=6500)
        self.assertEqual((response.status_code, response.data["code"]), (400, "price_changed"))
        self.assertFalse(Booking.objects.exists())

    # ── Trajets réservables ──
    def test_only_open_segments_are_bookable_online(self):
        with self.at(local(8, 12)):
            for trip, a, b, ok in (
                (self.out, "Parakou", "Bohicon", True), (self.out, "Parakou", "Cotonou", True),
                (self.back, "Cotonou", "Parakou", True), (self.out, "Parakou", "Savè", False),
                (self.out, "Parakou", "Dassa", False), (self.back, "Cotonou", "Bohicon", False),
                (self.out, "Savè", "Bohicon", False),
            ):
                response = self.book(a, b, trip)
                self.assertEqual(response.status_code, 201 if ok else 400, (a, b, response.data))
                if not ok:
                    self.assertEqual(response.data["code"], "online_not_bookable")
                    self.assertIn("Contactez l'agence", str(response.data["detail"]))

    def test_single_ticket_route_applies_the_same_rules(self):
        self.client.force_authenticate(self.staff["CLIENT"])
        with self.at(local(8, 12)):
            for url in ("/api/v1/client/tickets/", "/api/v1/tickets/"):
                response = self.client.post(url, {
                    "trip": self.out.pk, "seat": self.seat(20).pk, "passenger_name": "TEST", "emergency_contact": "90000098",
                    "terms_version": TERMS_VERSIONS[-1],
                    "origin": str(self.places["Savè"].pk), "destination": str(self.places["Bohicon"].pk)}, format="json")
                self.assertEqual((response.status_code, response.data.get("code")), (400, "online_not_bookable"), url)

    def test_cutoff_on_travel_day(self):
        with self.at(local(10, 5, 59)):
            self.assertEqual(self.book("Parakou", "Cotonou").status_code, 201)
        with self.at(local(10, 6)):
            self.assertEqual(self.book("Parakou", "Cotonou").data["code"], "online_cutoff_passed")
        SystemSetting.objects.create(key="online_cutoff_time", value="06:30")
        with self.at(local(10, 6, 15)):
            self.assertEqual(self.book("Parakou", "Cotonou").status_code, 201)

    # ── Montée en cours de ligne ──
    def test_intermediate_boarding_until_the_day_before_at_full_price(self):
        with self.at(local(9, 23, 59)):
            for trip, cities, end in (
                (self.out, ["Savè", "Glazoué", "Dassa", "Bohicon"], "Cotonou"),
                (self.back, ["Savè", "Glazoué", "Dassa", "Bohicon"], "Parakou"),
            ):
                for city in cities:
                    response = self.book(city, end, trip)
                    self.assertEqual(response.status_code, 201, (city, response.data))
                    booking = Booking.objects.latest("pk")
                    self.assertEqual((booking.amount, booking.origin.name), (6500, city))

    def test_intermediate_boarding_is_refused_on_travel_day(self):
        with self.at(local(10, 0, 0, 1)):
            response = self.book("Savè", "Cotonou")
        self.assertEqual((response.status_code, response.data["code"]), (400, "online_intermediate_same_day"))

    def test_intermediate_trip_list_carries_price_and_call_notice(self):
        with self.at(local(8, 12)):
            payload = self.client.get("/api/v1/client/trips/", {
                "origin": self.places["Dassa"].pk, "destination": self.places["Cotonou"].pk}).json()
        rows = payload["results"]
        self.assertEqual(float(rows[0]["current_fare"]["amount"]), 6500)
        self.assertTrue(rows[0]["online_sale"]["allowed"])
        self.assertIn("appellera", rows[0]["online_sale"]["notice"])

    def test_intermediate_online_is_closed_by_default_but_staff_still_sell(self):
        for row in (None, False):
            SystemSetting.objects.filter(key="online_intermediate_enabled").delete()
            if row is not None:
                SystemSetting.objects.create(key="online_intermediate_enabled", value=row)
            with self.at(local(8, 12)):
                for trip, cities, end in (
                    (self.out, ["Savè", "Glazoué", "Dassa", "Bohicon"], "Cotonou"),
                    (self.back, ["Savè", "Glazoué", "Dassa", "Bohicon"], "Parakou"),
                ):
                    for city in cities:
                        response = self.book(city, end, trip)
                        self.assertEqual((response.status_code, response.data["code"]), (400, "online_not_bookable"), city)
                self.assertEqual(self.book("Parakou", "Cotonou").status_code, 201)
                self.assertEqual(self.book("Cotonou", "Parakou", self.back).status_code, 201)
                rows = self.client.get("/api/v1/client/segments/", {"direction": "aller", "scope": "all"}).json()["segments"]
                opened = {(r["origin"], r["destination"]) for r in rows if r["online_boarding"]}
                self.assertEqual(opened, {("Parakou", "Cotonou"), ("Parakou", "Bohicon")})
        with self.at(local(8, 12)):
            self.assertEqual(self.sell("COUNTER", "Savè", "Cotonou", self.seat(30)).status_code, 201)

    # ── Trajet complet, montée en cours de route ──
    def test_full_trip_boarding_in_a_crossed_city(self):
        SystemSetting.objects.filter(key="online_intermediate_enabled").delete()
        point = {
            name: BoardingPoint.objects.create(location=self.places[name], name=f"{name} TEST", active=True)
            for name in ("Savè", "Dassa")
        }
        for moment, trip, a, b, city, price in (
            (local(9, 12), self.out, "Parakou", "Cotonou", "Savè", 6500),
            (local(10, 5), self.out, "Parakou", "Cotonou", "Dassa", 7000),
            (local(10, 12), self.back, "Cotonou", "Parakou", "Savè", 6500),
        ):
            with self.at(moment):
                response = self.book(a, b, trip, boarding_point_id=point[city].pk)
                self.assertEqual(response.status_code, 201, response.data)
                booking = Booking.objects.latest("pk")
                ticket = booking.tickets.get()
                self.assertEqual((booking.amount, booking.origin.name, booking.boarding_point_name), (price, a, f"{city} TEST"))
                # Place tenue depuis le départ du bus.
                ticket.seat.refresh_from_db()
                self.assertEqual((ticket.seat.trip_id, ticket.seat.status), (trip.pk, "HELD"))
                self.assertEqual(ticket.boarding_display, f"{city} TEST (en cours de route)")
                self.assertEqual(ticket.segment_label, f"{a} → {b}")
        with self.at(local(8, 12)):
            # Pas sur un tronçon, pas dans une ville hors du parcours, pas un point désactivé, pas à la descente.
            other = BoardingPoint.objects.create(location=Location.objects.create(name="Hors ligne TEST"), name="X TEST", active=True)
            self.assertEqual(self.book("Parakou", "Bohicon", boarding_point_id=point["Savè"].pk).status_code, 400)
            self.assertEqual(self.book("Parakou", "Cotonou", boarding_point_id=other.pk).status_code, 400)
            self.assertEqual(self.book("Parakou", "Cotonou", alighting_point_id=point["Savè"].pk).status_code, 400)
            BoardingPoint.objects.filter(pk=point["Savè"].pk).update(active=False)
            self.assertEqual(self.book("Parakou", "Cotonou", boarding_point_id=point["Savè"].pk).status_code, 400)

    def test_en_route_points_are_offered_at_the_start_only_and_agency_is_warned(self):
        point = BoardingPoint.objects.create(location=self.places["Savè"], name="Savè TEST", active=True)
        with self.at(local(9, 12)):
            rows = self.client.get("/api/v1/client/trips/", {
                "origin": self.places["Parakou"].pk, "destination": self.places["Cotonou"].pk}).json()["results"]
            stops = rows[0]["route_detail"]["stops"]
            self.assertIn("Savè TEST (en cours de route)", [p["name"] for p in stops[0]["boarding_points"]])
            self.assertNotIn(point.pk, [p["id"] for p in stops[-1]["boarding_points"]])
            sold = self.sell("COUNTER", "Parakou", "Cotonou", self.seat(30), boarding_point_id=point.pk)
            self.assertEqual(sold.status_code, 201, sold.data)
            self.client.force_authenticate(self.staff["COUNTER"])
            cities = self.client.get("/api/v1/staff/boardings/").json()["cities"]
            self.assertEqual([c["city"] for c in cities], ["Savè TEST"])
        with self.at(local(10, 8)):
            self.client.force_authenticate(self.staff["CONTROLLER"])
            seats = self.client.get("/api/v1/staff/boardings/trip/", {"trip": self.out.pk}).json()["seats"]
            self.assertEqual([(s["city"], s["seat"]) for s in seats], [("Savè TEST", "30")])

    def test_catalog_shows_both_prices(self):
        rows = self.client.get("/api/v1/client/segments/", {"direction": "aller", "scope": "all"}).json()["segments"]
        row = next(r for r in rows if (r["origin"], r["destination"]) == ("Savè", "Cotonou"))
        self.assertEqual((row["advance_price_fcfa"], row["onboard_price_fcfa"], row["online_boarding"]), (6500, 6000, True))
        row = next(r for r in rows if (r["origin"], r["destination"]) == ("Dassa", "Cotonou"))
        self.assertEqual((row["advance_price_fcfa"], row["onboard_price_fcfa"]), (6500, None))
        row = next(r for r in rows if (r["origin"], r["destination"]) == ("Parakou", "Savè"))
        self.assertEqual((row["online_boarding"], row["price_fcfa"]), (False, 3500))

    def test_staff_sell_every_segment_and_controller_at_segment_price(self):
        with self.at(local(10, 8)):
            response = self.sell("CONTROLLER", "Parakou", "Savè", self.seat(10))
            self.assertEqual(response.status_code, 201, response.data)
            self.assertEqual(Booking.objects.latest("pk").amount, 3500)
            self.assertEqual(self.sell("COUNTER", "Savè", "Bohicon", self.seat(11)).status_code, 201)
            self.assertEqual(self.sell("ADMIN", "Parakou", "Cotonou", self.seat(12)).status_code, 201)
            self.assertEqual(Booking.objects.latest("pk").amount, 7000)

    # ── Places ──
    def test_agency_seats_look_taken_to_clients_only(self):
        with self.at(local(8, 12)):
            for user, expected in ((None, "PAID"), ("CLIENT", "PAID"), ("COUNTER", "AVAILABLE"), ("ADMIN", "AVAILABLE"), ("CONTROLLER", "AVAILABLE")):
                self.client.force_authenticate(self.staff[user] if user else None)
                for url in ("/api/v1/seats/", "/api/v1/client/seats/"):
                    payload = self.client.get(url, {"trip": self.out.pk, "page_size": 100}).json()
                    rows = payload["results"] if isinstance(payload, dict) else payload
                    shown = {r["number"]: r["status"] for r in rows}
                    for number in ("1", "2", "3", "4"):
                        if number in shown:
                            self.assertEqual(shown[number], expected, (user, url))
                    # Le repère « place de l'agence » n'est donné qu'au personnel.
                    marked = {r["number"] for r in rows if r.get("agency_reserved")}
                    self.assertEqual(bool(marked), expected == "AVAILABLE" and bool(rows), (user, url))

    def test_unsold_agency_seats_are_never_counted_as_taken_or_paid(self):
        with self.at(local(8, 12)):
            self.client.force_authenticate(self.staff["ADMIN"])
            trip = self.client.get(f"/api/v1/trips/{self.out.pk}/").json()
            self.assertEqual((trip["taken_seats"], trip["available_seats"]), (0, 40))
            point = self.client.get("/api/v1/staff/sales/summary/").json()
            self.assertEqual((point["sold_tickets"], point["cash_fcfa"], point["mobile_money_fcfa"]), (0, 0, 0))
        with self.at(local(10, 8)):
            self.assertEqual(self.sell("COUNTER", "Parakou", "Cotonou", self.seat(1)).status_code, 201)
            self.client.force_authenticate(self.staff["COUNTER"])
            point = self.client.get("/api/v1/staff/sales/summary/").json()
            # Vendue par un agent : comptée une fois, au prix du trajet.
            self.assertEqual((point["sold_tickets"], point["cash_fcfa"]), (1, 7000))
            self.client.force_authenticate(self.staff["ADMIN"])
            trip = self.client.get(f"/api/v1/trips/{self.out.pk}/").json()
            self.assertEqual((trip["taken_seats"], trip["available_seats"]), (1, 40))

    def test_any_agency_member_sells_front_seats_but_never_a_client(self):
        with self.at(local(10, 8)):
            for number, role in ((1, "COUNTER"), (3, "ADMIN"), (4, "CONTROLLER")):
                self.assertEqual(self.sell(role, "Parakou", "Cotonou", self.seat(number)).status_code, 201, role)
        with self.at(local(8, 12)):
            response = self.client.post(URL, {"trip": self.out.pk, "contact_phone": "90000099", "emergency_contact": "90000098",
                                               "terms_version": TERMS_VERSIONS[-1], "passengers": [{"full_name": "TEST", "seat": self.seat(2).pk}]}, format="json")
            self.assertEqual(response.data["code"], "seat_reserved")

    def test_automatic_assignment_never_takes_reserved_seats_and_stops_at_forty(self):
        with self.at(local(8, 12)):
            for _ in range(5):
                reserve_booking(trip=self.out, passengers=[{"full_name": "TEST"}] * 8)
            taken = set(self.out.seats.exclude(status="AVAILABLE").values_list("number", flat=True))
            self.assertEqual(len(taken), 40)
            self.assertFalse(taken & {"1", "2", "3", "4"})
            self.assertEqual(ordinary_remaining(Trip.objects.get(pk=self.out.pk)), 0)
            response = self.book("Parakou", "Cotonou")
            self.assertEqual((response.data["code"], str(response.data["detail"])), ("trip_full", FULL_MESSAGE))
        with self.at(local(10, 8)):
            # Le contrôleur garde ses quatre places ; la 45e, non expliquée, reste fermée.
            release_expired_holds()
            Seat.objects.filter(trip=self.out).exclude(number__in=["1", "2", "3", "4", "45"]).update(status="PAID")
            refused = self.sell("COUNTER", "Parakou", "Cotonou", self.seat(45))
            self.assertEqual(refused.data["code"], "trip_full")
            self.assertIn("places de l'agence", str(refused.data["detail"]))
            self.assertEqual(self.sell("CONTROLLER", "Parakou", "Cotonou", self.seat(4)).status_code, 201)

    def test_late_payment_never_exceeds_sellable_seats(self):
        with self.at(local(8, 12)):
            booking, _ = reserve_booking(trip=self.out, passengers=[{"full_name": "TEST"}])
        with self.at(local(8, 13)):
            release_expired_holds()
            own = booking.tickets.get().seat_id
            for seat in list(self.out.seats.exclude(number__in=["1", "2", "3", "4"]).exclude(pk=own))[:40]:
                Seat.objects.filter(pk=seat.pk).update(status="PAID")
            self.assertFalse(recover_expired_booking_seats(Booking.objects.get(pk=booking.pk)))

    # ── Contact d'urgence ──
    def test_emergency_contact_is_required_on_every_sale(self):
        with self.at(local(10, 5)):
            for value in ("", "abc"):
                response = self.book("Parakou", "Cotonou", emergency_contact=value)
                self.assertEqual((response.status_code, response.data["code"]), (400, "emergency_contact_required"))
            for role in ("COUNTER", "CONTROLLER", "ADMIN"):
                response = self.sell(role, "Parakou", "Cotonou", self.seat(20), emergency_contact="")
                self.assertEqual(response.data["code"], "emergency_contact_required")
            self.assertFalse(Booking.objects.exists())
            self.assertEqual(self.book("Parakou", "Cotonou").status_code, 201)
        self.assertEqual(Booking.objects.get().emergency_contact, "90000098")

    def test_admin_can_suspend_the_requirement(self):
        SystemSetting.objects.create(key="emergency_contact_required", value=False)
        with self.at(local(8, 12)):
            self.assertEqual(self.book("Parakou", "Cotonou", emergency_contact="").status_code, 201)

    # ── Réglages /admin ──
    def test_admin_edits_rules_and_they_are_logged(self):
        fare = SegmentFare.objects.get(start__location__name="Parakou", end__location__name="Savè")
        url = f"/api/v1/segment-fares/{fare.pk}/"
        self.client.force_authenticate(self.staff["COUNTER"])
        self.assertEqual(self.client.patch(url, {"online_forward": True}, format="json").status_code, 403)
        self.client.force_authenticate(self.staff["ADMIN"])
        response = self.client.patch(url, {"amount": 3500, "same_day_amount": 4000, "online_forward": True}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        fare.refresh_from_db()
        self.assertEqual((fare.amount, fare.same_day_amount, fare.online_forward, fare.online_backward), (3500, 4000, True, False))
        self.assertIn("jour J", SegmentFareChange.objects.first().note)
        self.client.patch(url, {"same_day_amount": ""}, format="json")
        fare.refresh_from_db()
        self.assertIsNone(fare.same_day_amount)
        self.client.force_authenticate(None)
        with self.at(local(8, 12)):
            self.assertEqual(self.book("Parakou", "Savè").status_code, 201)

    # ── Montées à confirmer ──
    def paid(self, *args, **extra):
        self.assertEqual(self.book(*args, **extra).status_code, 201)
        booking = Booking.objects.latest("pk")
        booking.tickets.update(status=Ticket.Status.ISSUED)
        Booking.objects.filter(pk=booking.pk).update(status=Booking.Status.CONFIRMED)
        return booking

    def test_boardings_to_confirm_for_tomorrow_grouped_by_city(self):
        with self.at(local(9, 12)):
            savè = self.paid("Savè", "Cotonou")
            self.paid("Parakou", "Cotonou")
            self.book("Dassa", "Cotonou")  # non payée : absente
            self.paid("Bohicon", "Parakou", self.back)  # après-demain : absente
            for role, code in (("CLIENT", 403), ("CONTROLLER", 403), ("COUNTER", 200), ("ADMIN", 200)):
                self.client.force_authenticate(self.staff[role])
                response = self.client.get("/api/v1/staff/boardings/")
                self.assertEqual(response.status_code, code, role)
            data = response.json()
            self.assertEqual([group["city"] for group in data["cities"]], ["Savè"])
            row = data["cities"][0]["bookings"][0]
            self.assertEqual((row["booking"], row["phone"], row["direction"]), (savè.pk, "90000099", "Parakou → Cotonou"))
            self.assertFalse(row["contacted"])
            self.assertEqual(self.client.post(f"/api/v1/staff/boardings/{savè.pk}/contacted/", {"contacted": True}, format="json").status_code, 200)
            self.assertTrue(self.client.get("/api/v1/staff/boardings/").json()["cities"][0]["bookings"][0]["contacted"])

    def test_controller_sees_the_boardings_of_todays_trip_only(self):
        with self.at(local(9, 12)):
            self.paid("Savè", "Cotonou")
        self.client.force_authenticate(self.staff["CONTROLLER"])
        with self.at(local(10, 8)):
            rows = self.client.get("/api/v1/staff/boardings/trip/", {"trip": self.out.pk}).json()["seats"]
            self.assertEqual([(r["city"], r["phone"]) for r in rows], [("Savè", "90000099")])
            # Autre jour : aucune donnée, mais pas d'erreur (l'écran « Montées à confirmer » de l'application
            # interroge tous les départs en vente et échouait en entier sur le premier départ d'un autre jour).
            other_day = self.client.get("/api/v1/staff/boardings/trip/", {"trip": self.back.pk})
            self.assertEqual((other_day.status_code, other_day.json()), (200, {"seats": []}))
            self.assertEqual(self.client.get("/api/v1/staff/boardings/trip/", {"trip": 999999}).status_code, 400)

    def test_staff_edit_the_emergency_contact_and_it_is_logged(self):
        with self.at(local(9, 12)):
            booking = self.paid("Parakou", "Cotonou")
            url = f"/api/v1/staff/boardings/{booking.pk}/emergency-contact/"
            self.client.force_authenticate(self.staff["CLIENT"])
            self.assertEqual(self.client.post(url, {"emergency_contact": "90000097"}, format="json").status_code, 403)
            self.client.force_authenticate(self.staff["COUNTER"])
            self.assertEqual(self.client.post(url, {"emergency_contact": ""}, format="json").status_code, 400)
            self.assertEqual(self.client.post(url, {"emergency_contact": "90000097"}, format="json").status_code, 200)
        booking.refresh_from_db()
        self.assertEqual(booking.emergency_contact, "90000097")
        self.assertEqual(booking.emergency_changes.get().changed_by, self.staff["COUNTER"])

    def test_vehicle_seat_rules_cannot_exceed_capacity(self):
        self.vehicle.sellable_seats = 42
        with self.assertRaises(ValidationError):
            self.vehicle.full_clean()

    def test_migration_0036_opens_only_the_three_decided_directions(self):
        import importlib

        from django.apps import apps

        SegmentFare.objects.update(online_forward=True, online_backward=True)
        importlib.import_module("apps.core.migrations.0036_online_bookable_segments").close_others(apps, None)
        opened = {
            (f.start.location.name, f.end.location.name, f.online_forward, f.online_backward)
            for f in SegmentFare.objects.all() if f.online_forward or f.online_backward
        }
        self.assertEqual(opened, {("Parakou", "Bohicon", True, False), ("Parakou", "Cotonou", True, True)})

    # ── Transition de l'application (lot correctif) ──
    OLD_APPS = ({"HTTP_X_AXIS_CLIENT": "app-mobile"}, {"HTTP_USER_AGENT": "Dart/3.9 (dart:io)"})
    NEW_APP = {"HTTP_X_AXIS_CLIENT": "app-mobile", "HTTP_X_AXIS_APP_VERSION": "TEST"}

    def bare(self, headers, **extra):
        return self.client.post(URL, {
            "trip": self.out.pk, "origin": str(self.places["Parakou"].pk), "destination": str(self.places["Cotonou"].pk),
            "contact_phone": "90000099", "passengers": [{"full_name": "Passager TEST"}], **extra}, format="json", **headers)

    def test_old_app_still_sells_without_emergency_contact_nor_terms(self):
        with self.at(local(8, 12)):
            for headers in self.OLD_APPS:
                response = self.bare(headers)
                self.assertEqual(response.status_code, 201, response.data)
        self.assertFalse(SaleTermsAcceptance.objects.exists())

    def test_site_and_new_app_must_send_both(self):
        with self.at(local(8, 12)):
            for headers in ({}, self.NEW_APP):
                self.assertEqual(self.bare(headers, terms_version=TERMS_VERSIONS[-1]).data["code"], "emergency_contact_required")
                for version in ("", "2000-01-01"):
                    response = self.bare(headers, emergency_contact="90000098", terms_version=version)
                    self.assertEqual((response.status_code, response.data["code"]), (400, "terms_required"))
            self.assertFalse(Booking.objects.exists())

    def test_old_app_cannot_claim_an_unknown_terms_version(self):
        with self.at(local(8, 12)):
            self.assertEqual(self.bare(self.OLD_APPS[0], terms_version="2000-01-01").data["code"], "terms_required")

    def test_tolerance_can_be_closed_and_never_covers_staff(self):
        with self.at(local(10, 8)):
            self.client.credentials(**self.OLD_APPS[0])
            response = self.sell("CONTROLLER", "Parakou", "Cotonou", self.seat(20), emergency_contact="")
            self.assertEqual(response.data["code"], "emergency_contact_required")
        SystemSetting.objects.create(key="legacy_app_tolerated", value=False)
        with self.at(local(8, 12)):
            self.assertEqual(self.bare(self.OLD_APPS[0]).status_code, 400)

    def test_acceptance_is_recorded_with_version_and_channel(self):
        with self.at(local(8, 12)):
            for headers, channel, version in (({}, "site", ""), (self.NEW_APP, "app", "TEST")):
                response = self.bare(headers, emergency_contact="90000098", terms_version=TERMS_VERSIONS[-1])
                self.assertEqual(response.status_code, 201, response.data)
                row = SaleTermsAcceptance.objects.get(booking_id=response.data["id"])
                self.assertEqual((row.version, row.channel, row.app_version), (TERMS_VERSIONS[-1], channel, version))
            self.client.force_authenticate(self.staff["CLIENT"])
            response = self.client.post("/api/v1/client/tickets/", {
                "trip": self.out.pk, "seat": self.seat(20).pk, "passenger_name": "TEST", "emergency_contact": "90000098",
                "terms_version": TERMS_VERSIONS[-1]}, format="json")
            self.assertEqual(response.status_code, 201, response.data)
            self.assertTrue(SaleTermsAcceptance.objects.filter(ticket_id=response.data["id"]).exists())

    def test_counter_pays_the_full_fare_in_advance_and_the_segment_fare_on_travel_day(self):
        for trip, city, end, day_price in ((self.out, "Savè", "Cotonou", 6000), (self.back, "Bohicon", "Parakou", 6000)):
            travel = 10 if trip == self.out else 11
            for role, seat in (("COUNTER", 20), ("ADMIN", 21)):
                with self.at(local(travel - 1, 23, 59)):
                    options = self.staff_price(role, trip, city, end)
                    self.assertEqual(self.sell(role, city, end, self.seat(seat, trip), trip).status_code, 201)
                    self.assertEqual((options, Booking.objects.latest("pk").amount), (6500, 6500))
                with self.at(local(travel, 0, 0, 1)):
                    options = self.staff_price(role, trip, city, end)
                    self.assertEqual(self.sell(role, city, end, self.seat(seat + 5, trip), trip).status_code, 201)
                    self.assertEqual((options, Booking.objects.latest("pk").amount), (day_price, day_price))

    def staff_price(self, role, trip, city, end):
        """Prix montré à l'agent : le même que celui facturé."""
        self.client.force_authenticate(self.staff[role])
        rows = self.client.get("/api/v1/staff/sales/options/").json()["trips"]
        segment = next(s for t in rows if t["id"] == trip.pk for s in t["segments"] if (s["origin"], s["destination"]) == (city, end))
        self.client.force_authenticate(None)
        return int(float(segment["quotes"][0]["total"]))

    def test_unpriced_segment_is_sold_in_advance_only(self):
        with self.at(local(9, 12)):
            self.assertEqual(self.sell("COUNTER", "Dassa", "Cotonou", self.seat(20)).status_code, 201)
        with self.at(local(10, 8)):
            response = self.sell("CONTROLLER", "Dassa", "Cotonou", self.seat(21))
            self.assertEqual(response.data["code"], "segment_fare_missing")
        self.client.force_authenticate(self.staff["ADMIN"])
        rows = self.client.get("/api/v1/segment-fares/missing/").json()
        self.assertIn(("Dassa", "Cotonou"), [(r["origin"], r["destination"]) for r in rows])

    def test_agency_segments_keep_their_own_fare_everywhere(self):
        SystemSetting.objects.filter(key="online_intermediate_enabled").delete()
        with self.at(local(8, 12)):
            for city, end, trip, price in (("Savè", "Cotonou", self.out, 6000), ("Bohicon", "Cotonou", self.out, 3000), ("Bohicon", "Parakou", self.back, 6000)):
                row = self.client.get("/api/v1/client/trips/search/", {
                    "origin": self.places[city].pk, "destination": self.places[end].pk, "date": trip.departure_at.date().isoformat()}).json()
                rows = row["results"] if isinstance(row, dict) else row
                found = next(item for item in rows if item["id"] == trip.pk)
                self.assertEqual(int(float(found["current_fare"]["amount"])), price, city)
                for role in ("COUNTER", "ADMIN"):
                    self.assertEqual(self.staff_price(role, trip, city, end), price, (role, city))
            self.assertEqual(self.sell("COUNTER", "Savè", "Cotonou", self.seat(31)).status_code, 201)
            self.assertEqual(int(Ticket.objects.latest("pk").amount), 6000)
            # Le trajet complet ne change pas.
            self.assertEqual(self.staff_price("COUNTER", self.out, "Parakou", "Cotonou"), 6500)

    def test_controller_sells_upcoming_departures_at_the_right_price(self):
        with self.at(local(8, 12)):
            self.assertEqual(self.staff_price("CONTROLLER", self.out, "Parakou", "Cotonou"), 6500)
            response = self.sell("CONTROLLER", "Parakou", "Cotonou", self.seat(20))
            self.assertEqual(response.status_code, 201, response.data)
            self.assertEqual(int(Booking.objects.latest("pk").amount), 6500)
        with self.at(local(10, 6)):
            self.assertEqual(self.staff_price("CONTROLLER", self.out, "Parakou", "Cotonou"), 7000)
            self.assertEqual(self.sell("CONTROLLER", "Parakou", "Cotonou", self.seat(21)).status_code, 201)
            self.assertEqual(int(Booking.objects.latest("pk").amount), 7000)

    def test_published_app_gets_today_and_next_departure_only(self):
        later = Trip.objects.create(route=self.forward, vehicle=self.vehicle, departure_at=local(12, 7))
        self.client.force_authenticate(self.staff["CONTROLLER"])
        with self.at(local(8, 12)):
            short = {row["id"] for row in self.client.get("/api/v1/staff/sales/options/").json()["trips"]}
            full = {row["id"] for row in self.client.get("/api/v1/staff/sales/options/", {"all": "1"}).json()["trips"]}
        self.assertEqual(short, {self.out.pk})
        self.assertEqual(full, {self.out.pk, self.back.pk, later.pk})

    def test_axis_commands_refuse_once_sales_exist(self):
        for command in ("apply_axis", "apply_axis_fares"):
            call_command(command, stdout=StringIO())
        before = list(SegmentFare.objects.order_by("pk").values_list("amount", "same_day_amount", "online_forward", "online_backward"))
        with self.at(local(8, 12)):
            self.book("Parakou", "Cotonou")
        for command in ("apply_axis", "apply_axis_fares", "init_weekly_schedule"):
            with self.assertRaisesMessage(CommandError, "des ventes existent"):
                call_command(command, stdout=StringIO())
        after = list(SegmentFare.objects.order_by("pk").values_list("amount", "same_day_amount", "online_forward", "online_backward"))
        self.assertEqual(before, after)
