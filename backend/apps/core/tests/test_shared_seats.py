"""Ventes de l'agence : un siège n'est occupé que sur le tronçon vendu (décision d'Eddy du 13/12/2026)."""
from datetime import datetime, time, timedelta

from django.utils import timezone

from apps.core.models import Booking, PaymentMethod, Seat, Ticket, Trip, User
from apps.core.services import release_expired_holds, reserve_booking

from .test_segments import ORDER, SegmentsTestCase


class SharedSeatTests(SegmentsTestCase):
    def setUp(self):
        super().setUp()
        self.trip = self.departure(self.forward)
        Trip.objects.filter(pk=self.trip.pk).update(
            departure_at=timezone.make_aware(datetime.combine(timezone.localdate(), time(hour=23, minute=59)))
        )
        self.trip.refresh_from_db()
        self.cash = PaymentMethod.objects.create(code="especes", label="Espèces", active=True)
        self.counter = User.objects.create_user(username="test-guichet-troncon", password="secret", role=User.Role.COUNTER)
        self.client.force_authenticate(self.counter)
        self.n = 0

    def sell(self, start, end, seat=None):
        self.n += 1
        body = {"idempotency_key": f"test-partage-{self.n:03d}", "trip": self.trip.pk, "passenger_name": "TEST",
                "payment_method": self.cash.pk, "emergency_contact": "0190000001",
                "origin": str(self.places[start].pk), "destination": str(self.places[end].pk)}
        if seat is not None:
            body["seat"] = seat.pk
        return self.client.post("/api/v1/staff/sales/sell/", body, format="json")

    def seat_of(self, response):
        return Ticket.objects.get(reference=response.data["booking"]["tickets"][0]["reference"]).seat

    def test_a_seat_freed_on_the_way_is_sold_again_by_the_agency(self):
        first, middle, last = ORDER[0], ORDER[1], ORDER[-1]
        for _ in range(4):  # car de 4 places plein de first à middle
            self.assertEqual(self.sell(first, middle).status_code, 201)
        response = self.sell(middle, last)
        self.assertEqual(response.status_code, 201, response.data)
        # Jamais deux passagers en même temps : le tronçon first → last chevauche tout.
        refused = self.sell(first, last)
        self.assertEqual(refused.status_code, 400, refused.data)

    def test_overlapping_segment_never_shares_a_seat(self):
        first, middle, last = ORDER[0], ORDER[1], ORDER[-1]
        seat = self.trip.seats.order_by("number").first()
        self.assertEqual(self.sell(first, middle, seat=seat).status_code, 201)
        self.assertEqual(self.sell(first, last, seat=seat).status_code, 400)  # chevauchement
        again = self.sell(middle, last, seat=seat)
        self.assertEqual(again.status_code, 201, again.data)  # à la descente : libre

    def test_online_ticket_keeps_its_seat_on_the_whole_route(self):
        booking, _ = reserve_booking(
            trip=self.trip, passengers=[{"full_name": "TEST en ligne", "seat": self.trip.seats.order_by("number").first()}],
            origin=self.places[ORDER[0]], destination=self.places[ORDER[1]],
        )
        Ticket.objects.filter(booking=booking).update(status=Ticket.Status.ISSUED)
        Seat.objects.filter(pk=booking.tickets.get().seat_id).update(status=Seat.Status.PAID)
        for _ in range(3):
            self.assertEqual(self.sell(ORDER[0], ORDER[1]).status_code, 201)
        # Les 3 places de l'agence se libèrent ; la place en ligne, jamais.
        sold = [self.seat_of(self.sell(ORDER[1], ORDER[-1])) for _ in range(3)]
        self.assertNotIn(booking.tickets.get().seat_id, [seat.pk for seat in sold])
        self.assertEqual(self.sell(ORDER[1], ORDER[-1]).status_code, 400)

    def test_an_expired_hold_never_frees_a_seat_still_paid_on_another_segment(self):
        seat = self.trip.seats.order_by("number").first()
        self.assertEqual(self.sell(ORDER[0], ORDER[1], seat=seat).status_code, 201)
        reserve_booking(
            trip=self.trip, passengers=[{"full_name": "TEST attente", "seat": seat}], channel=Ticket.Channel.COUNTER,
            sold_by=self.counter, origin=self.places[ORDER[1]], destination=self.places[ORDER[-1]], share_seats=True,
        )
        seat.refresh_from_db()
        self.assertEqual(seat.status, Seat.Status.PAID)
        release_expired_holds(timezone.now() + timedelta(days=1))
        seat.refresh_from_db()
        self.assertEqual(seat.status, Seat.Status.PAID)
        self.assertEqual(Booking.objects.filter(status=Booking.Status.EXPIRED).count(), 1)

    def test_seat_list_shows_seats_freed_on_the_segment_to_the_agent_only(self):
        seat = self.trip.seats.order_by("number").first()
        self.sell(ORDER[0], ORDER[1], seat=seat)
        query = {"trip": self.trip.pk, "origin": self.places[ORDER[1]].pk, "destination": self.places[ORDER[-1]].pk}

        def status_for(user):
            self.client.force_authenticate(user)
            rows = self.client.get("/api/v1/client/seats/", query).json()
            rows = rows.get("results", rows) if isinstance(rows, dict) else rows
            return next(row["status"] for row in rows if row["id"] == seat.pk)

        self.assertEqual(status_for(self.counter), "AVAILABLE")  # agent : libre après la descente
        self.assertNotEqual(status_for(None), "AVAILABLE")  # client : inchangé
