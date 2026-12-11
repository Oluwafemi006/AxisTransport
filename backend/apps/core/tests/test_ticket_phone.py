"""Téléphone du client sur le billet : présent, mais masqué au milieu (le lien du billet circule)."""
from django.core.cache import cache
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from apps.core.models import Ticket
from apps.core.serializers import masked_phone

from .factories import build_operational_context


class MaskedPhoneTests(SimpleTestCase):
    def test_masks_the_middle(self):
        self.assertEqual(masked_phone("2290197022606"), "01 97 •• •• 06")
        self.assertEqual(masked_phone("22997022606"), "97 •• •• 06")
        self.assertEqual(masked_phone(""), "")


class TicketPhoneTests(APITestCase):
    def test_issued_ticket_shows_the_masked_phone_never_the_full_number(self):
        cache.clear()
        context = build_operational_context()
        trip = context["trip"]
        ticket = Ticket.objects.create(
            trip=trip, seat=trip.seats.order_by("number").first(), passenger_name="TEST Passager",
            passenger_phone="01 97 02 26 06", amount=1000, currency="XOF", status=Ticket.Status.ISSUED,
        )
        response = self.client.get(f"/api/v1/client/tickets/public/{ticket.reference}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["print_info"]["phone_display"], "01 97 •• •• 06")
        self.assertNotIn("0197022606", response.content.decode())
