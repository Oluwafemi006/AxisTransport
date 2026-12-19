"""Guichet : recherche de colis et étapes chargé, arrivé, remis."""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.models import Location, Parcel, Trip, User

from .factories import build_operational_context, pay_parcel_for_test

SEARCH = "/api/v1/parcels/counter-search/"


class ParcelDeskTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.ctx = build_operational_context()
        self.counter = User.objects.create_user(username="guichet_test", password="secret", role=User.Role.COUNTER)
        self.parcel = Parcel.objects.create(
            sender_name="Expéditeur TEST", sender_phone="01 00 00 00 09", recipient_name="Destinataire TEST",
            recipient_phone="+2290100000008", origin=self.ctx["origin"], destination=self.ctx["destination"], description="Carton TEST",
        )
        pay_parcel_for_test(self.parcel)  # un colis non payé n'avance pas au guichet
        self.trip = self.ctx["trip"]
        self.client.force_authenticate(self.counter)

    def find(self, query):
        return self.client.get(SEARCH, {"q": query})

    def step(self, action, **data):
        return self.client.post(f"/api/v1/parcels/{self.parcel.pk}/counter-step/", {"action": action, **data}, format="json")

    def depart(self):
        Trip.objects.filter(pk=self.trip.pk).update(departure_at=timezone.now() - timedelta(hours=2))

    def test_found_by_code_phones_and_names(self):
        for query in (self.parcel.tracking_number.lower(), "0100000009", "+229 01 00 00 00 08", "000008", "destinataire", "TEST expéditeur"):
            with self.subTest(query=query):
                response = self.find(query)
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual([row["id"] for row in response.data], [self.parcel.pk])
        self.assertEqual(self.find("inconnu").data, [])

    def test_too_short_query_is_refused(self):
        for query in ("", "ab", "12345", "%%%", "___"):
            with self.subTest(query=query):
                self.assertEqual(self.find(query).status_code, 400)

    def test_delivered_and_cancelled_parcels_are_found(self):
        for status, label in ((Parcel.Status.PICKED_UP, "Retiré"), (Parcel.Status.CANCELLED, "Annulé")):
            Parcel.objects.filter(pk=self.parcel.pk).update(status=status)
            row = self.find(self.parcel.tracking_number).data[0]
            self.assertEqual((row["state_label"], row["action"]), (label, None))

    def test_staff_search_but_only_counter_and_admin_note_steps(self):
        # Le contrôleur retrouve un colis (décision du 18/12/2026) mais ne note pas les étapes du guichet.
        for user, code in ((self.ctx["client"], 403), (self.ctx["controller"], 200), (self.ctx["admin"], 200)):
            self.client.force_authenticate(user)
            self.assertEqual(self.find("destinataire").status_code, code)
            if user != self.ctx["admin"]:
                self.assertIn(self.step("load", trip=self.trip.pk).status_code, (403, 404))
        self.client.force_authenticate(None)
        self.assertEqual(self.find("destinataire").status_code, 401)
        self.parcel.refresh_from_db()
        self.assertEqual(self.parcel.status, Parcel.Status.REGISTERED)

    def test_identity_is_never_returned(self):
        Parcel.objects.filter(pk=self.parcel.pk).update(pickup_recipient_identity="IDENTITE TEST")
        self.assertNotIn("IDENTITE TEST", str(self.find("destinataire").data))

    def test_full_cycle_with_agent_in_history(self):
        response = self.step("load", trip=self.trip.pk)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["state"], "loaded")
        self.depart()
        self.assertEqual(self.find("destinataire").data[0]["state_label"], "En route")
        self.assertEqual(self.step("arrive").data["state_label"], "Arrivé")
        self.assertEqual(self.step("deliver", identity="PIECE TEST").data["state_label"], "Retiré")
        self.parcel.refresh_from_db()
        self.assertEqual(self.parcel.pickup_recipient_identity, "PIECE TEST")
        history = list(self.parcel.status_history.all())
        self.assertEqual(len(history), 8)
        self.assertTrue(all(row.changed_by == self.counter for row in history))

    def test_not_arrived_before_departure(self):
        Trip.objects.filter(pk=self.trip.pk).update(departure_at=timezone.now() + timedelta(hours=2))
        self.step("load", trip=self.trip.pk)
        response = self.step("arrive")
        self.assertEqual(response.status_code, 400)
        self.assertIn("pas encore parti", str(response.data))

    def test_order_and_double_click_are_refused(self):
        self.assertEqual(self.step("arrive").status_code, 400)
        self.assertEqual(self.step("deliver", identity="PIECE TEST").status_code, 400)
        self.assertEqual(self.step("inconnue").status_code, 400)
        self.assertEqual(self.step("load", trip=self.trip.pk).status_code, 200)
        self.assertEqual(self.step("load", trip=self.trip.pk).status_code, 400)

    def test_load_needs_a_departure_in_the_right_direction(self):
        self.assertEqual(self.step("load").status_code, 400)
        self.assertEqual(self.step("load", trip="abc").status_code, 400)
        other = Location.objects.create(name="Ville hors ligne TEST")
        Parcel.objects.filter(pk=self.parcel.pk).update(origin=other)
        self.assertEqual(self.step("load", trip=self.trip.pk).status_code, 400)
        Parcel.objects.filter(pk=self.parcel.pk).update(origin=self.ctx["destination"], destination=self.ctx["origin"])
        self.assertEqual(self.step("load", trip=self.trip.pk).status_code, 400)

    def test_cancelled_trip_is_refused_and_nothing_changes(self):
        Trip.objects.filter(pk=self.trip.pk).update(status=Trip.Status.CANCELLED)
        self.assertEqual(self.step("load", trip=self.trip.pk).status_code, 400)
        self.parcel.refresh_from_db()
        self.assertEqual((self.parcel.status, self.parcel.trip_id), (Parcel.Status.REGISTERED, None))

    def test_delivery_needs_an_identity(self):
        Parcel.objects.filter(pk=self.parcel.pk).update(status=Parcel.Status.ARRIVED)
        self.assertEqual(self.step("deliver", identity="  ").status_code, 400)
        self.parcel.refresh_from_db()
        self.assertEqual(self.parcel.status, Parcel.Status.ARRIVED)
