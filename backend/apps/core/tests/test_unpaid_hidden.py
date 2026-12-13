"""Règle de l'agence : rien d'utilisable (numéro, photo, référence, QR) avant un paiement confirmé."""
from django.core.cache import cache
from rest_framework.test import APITestCase

from apps.core.models import Location, Parcel, ParcelPhoto, ParcelStatusHistory, PaymentMethod, Ticket, Transaction, User
from apps.core.serializers import TicketSerializer

from .factories import build_operational_context


class UnpaidParcelHiddenTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.parakou = Location.objects.create(name="Parakou", active=True)
        self.cotonou = Location.objects.create(name="Cotonou", active=True)
        self.cash = PaymentMethod.objects.create(code="especes", label="Espèces", active=True)
        self.counter = User.objects.create_user(username="test_guichet_u", password="s", role=User.Role.COUNTER)
        self.admin = User.objects.create_user(username="test_admin_u", password="s", role=User.Role.ADMIN)
        self.parcel = Parcel.objects.create(
            sender_name="TEST Exp", sender_phone="90000000", recipient_name="TEST Dest", recipient_phone="90000001",
            origin=self.parakou, destination=self.cotonou, description="TEST carton", amount=2000,
        )
        ParcelPhoto.objects.create(parcel=self.parcel, url="https://photos.test.invalid/1.jpg", public_id="TEST-1")
        ParcelStatusHistory.objects.create(parcel=self.parcel, to_status=Parcel.Status.REGISTERED, changed_by=self.counter)
        self.client.force_authenticate(self.counter)

    def pay_cash(self):
        return self.client.post(f"/api/v1/parcels/{self.parcel.pk}/pay/", {"payment_method": self.cash.pk}, format="json")

    def test_unpaid_parcel_shows_neither_number_nor_photo(self):
        number = self.parcel.tracking_number
        detail = self.client.get(f"/api/v1/parcels/{self.parcel.pk}/").json()
        self.assertEqual((detail["tracking_number"], detail["photo_urls"], detail["paid"]), ("", [], False))
        receipt = self.client.get(f"/api/v1/parcels/{self.parcel.pk}/receipt/").json()
        self.assertEqual(receipt["tracking_number"], "")
        self.assertEqual(receipt["photos"], [])
        self.assertNotIn(number, self.client.get("/api/v1/parcels/").content.decode())
        # Suivi public : même réponse qu'un code inconnu.
        self.assertEqual(self.client.get("/api/v1/client/parcels/track/", {"code": number}).status_code, 404)

    def test_number_and_photo_appear_once_paid(self):
        receipt = self.pay_cash().json()["receipt"]
        self.assertEqual(receipt["tracking_number"], self.parcel.tracking_number)
        self.assertEqual(receipt["photos"], ["https://photos.test.invalid/1.jpg"])  # photo sur le ticket colis
        detail = self.client.get(f"/api/v1/parcels/{self.parcel.pk}/").json()
        self.assertEqual(detail["tracking_number"], self.parcel.tracking_number)
        self.assertEqual(detail["photo_urls"], ["https://photos.test.invalid/1.jpg"])

    def test_unpaid_parcel_cannot_move_but_admin_can_cancel_it(self):
        moved = self.client.post(f"/api/v1/parcels/{self.parcel.pk}/transition/", {"status": Parcel.Status.DEPOSITED}, format="json")
        self.assertEqual(moved.status_code, 400)
        self.assertIn("non payé", str(moved.data))
        self.client.force_authenticate(self.admin)
        cancelled = self.client.post(
            f"/api/v1/parcels/{self.parcel.pk}/transition/", {"status": Parcel.Status.CANCELLED, "note": "TEST non payé"}, format="json"
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.data)

    def test_unpaid_parcel_is_not_counted_in_my_day(self):
        self.assertEqual(self.client.get("/api/v1/staff/sales/summary/").json()["parcels"], 0)
        self.pay_cash()
        self.assertEqual(self.client.get("/api/v1/staff/sales/summary/").json()["parcels"], 1)


class UnpaidTicketHiddenTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.context = build_operational_context()
        trip = self.context["trip"]
        self.ticket = Ticket.objects.create(
            trip=trip, seat=trip.seats.order_by("number").first(), passenger_name="TEST Passager",
            amount=1000, currency="XOF", status=Ticket.Status.HELD,
        )

    def test_held_ticket_has_no_reference_nor_qr(self):
        data = TicketSerializer(self.ticket).data
        self.assertEqual((data["reference"], data["qr_token"], data["public_url"]), ("", "", ""))
        self.assertEqual(self.client.get(f"/api/v1/client/tickets/public/{self.ticket.reference}/").status_code, 404)

    def test_issued_ticket_keeps_its_reference(self):
        Ticket.objects.filter(pk=self.ticket.pk).update(status=Ticket.Status.ISSUED)
        self.ticket.refresh_from_db()
        self.assertEqual(TicketSerializer(self.ticket).data["reference"], self.ticket.reference)
        self.assertEqual(self.client.get(f"/api/v1/client/tickets/public/{self.ticket.reference}/").status_code, 200)

    def test_cancelled_after_payment_keeps_its_reference(self):
        method = PaymentMethod.objects.create(code="especes_t", label="Espèces", active=True)
        Transaction.objects.create(payment_method=method, amount=1000, currency="XOF", ticket=self.ticket, status="SUCCEEDED")
        Ticket.objects.filter(pk=self.ticket.pk).update(status=Ticket.Status.CANCELLED)
        self.ticket.refresh_from_db()
        self.assertEqual(TicketSerializer(self.ticket).data["reference"], self.ticket.reference)
