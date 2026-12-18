"""Clients passés par l'agence : liste, recherche par nom ou numéro, fiche et historique (tous les agents)."""
from rest_framework.test import APITestCase

from apps.core.models import Parcel, Ticket, User

from .factories import build_operational_context, pay_parcel_for_test

CLIENTS = "/api/v1/staff/clients/"


class StaffClientTests(APITestCase):
    def setUp(self):
        self.ctx = build_operational_context()
        trip = self.ctx["trip"]
        seats = list(trip.seats.order_by("number"))
        Ticket.objects.create(
            trip=trip, seat=seats[0], passenger_name="TEST Koffi", passenger_phone="+229 01 97 02 26 06",
            amount=1000, currency="XOF", status=Ticket.Status.ISSUED,
        )
        Ticket.objects.create(
            trip=trip, seat=seats[1], passenger_name="TEST Koffi", passenger_phone="0197022606",
            amount=1000, currency="XOF", status=Ticket.Status.COMPLETED,
        )
        # Place seulement tenue, jamais payée : ce n'est pas un client.
        Ticket.objects.create(
            trip=trip, seat=seats[2], passenger_name="TEST Jamais payé", passenger_phone="0190000001",
            amount=1000, currency="XOF", status=Ticket.Status.HELD,
        )
        parcel = Parcel.objects.create(
            sender_name="TEST Awa", sender_phone="0166000000", recipient_name="TEST Dest", recipient_phone="0155000000",
            origin=self.ctx["origin"], destination=self.ctx["destination"],
        )
        pay_parcel_for_test(parcel)
        self.counter = User.objects.create_user(username="guichet-clients-test", password="TEST-x", role=User.Role.COUNTER)
        self.client.force_authenticate(self.counter)

    def test_every_agent_sees_the_list_one_line_per_number(self):
        data = self.client.get(CLIENTS).json()
        phones = {row["phone"]: row for row in data["results"]}
        self.assertEqual(set(phones), {"0197022606", "0166000000"})
        self.assertEqual(phones["0197022606"]["tickets"], 2)
        self.assertEqual(phones["0166000000"]["parcels"], 1)

    def test_search_by_name_or_number(self):
        by_name = self.client.get(CLIENTS, {"q": "koffi"}).json()["results"]
        self.assertEqual([row["phone"] for row in by_name], ["0197022606"])
        by_phone = self.client.get(CLIENTS, {"q": "66 00"}).json()["results"]
        self.assertEqual([row["phone"] for row in by_phone], ["0166000000"])

    def test_client_file_shows_the_whole_history(self):
        data = self.client.get(f"{CLIENTS}0197022606/").json()
        self.assertEqual(data["name"], "TEST Koffi")
        self.assertEqual(len(data["tickets"]), 2)

    def test_unknown_number_and_clients_are_refused(self):
        self.assertEqual(self.client.get(f"{CLIENTS}0190000001/").status_code, 404)
        client = User.objects.create_user(username="client-clients-test", password="TEST-x", role=User.Role.CLIENT)
        self.client.force_authenticate(client)
        self.assertEqual(self.client.get(CLIENTS).status_code, 403)
