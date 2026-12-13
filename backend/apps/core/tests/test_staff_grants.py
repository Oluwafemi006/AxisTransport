"""Droits par agent réglés par l'admin : rien ne change sans réglage ; Équipe & rôles reste à l'admin."""
from rest_framework.test import APITestCase

from apps.core.models import PaymentMethod, StaffGrantChange, User

from .factories import build_operational_context

SELL = "/api/v1/staff/sales/sell/"


class StaffGrantTests(APITestCase):
    def setUp(self):
        self.ctx = build_operational_context()
        self.admin = self.ctx["admin"]
        self.counter = User.objects.create_user(username="guichet-droits-test", password="TEST-x", role=User.Role.COUNTER)
        self.cash = PaymentMethod.objects.create(code="especes-test", label="Espèces TEST", active=True)

    def grant(self, **changes):
        self.client.force_authenticate(self.admin)
        response = self.client.post(f"/api/v1/users/{self.counter.pk}/grants/", {"changes": changes}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.client.force_authenticate(self.counter)
        return response.data

    def sell(self, n=1):
        seat = self.ctx["trip"].seats.order_by("number")[n - 1]
        return self.client.post(SELL, {"idempotency_key": f"test-droits-{n:04d}", "payment_method": self.cash.pk,
                                       "trip": self.ctx["trip"].pk, "seat": seat.pk, "passenger_name": "TEST"}, format="json")

    def test_nothing_changes_without_a_setting(self):
        self.client.force_authenticate(self.counter)
        self.assertEqual(self.client.get("/api/v1/auth/me/").json()["grants"], {"tabs": [], "actions_off": []})
        self.assertEqual(self.sell().status_code, 201)  # vente comme aujourd'hui
        self.assertEqual(self.client.get("/api/v1/dashboard/").status_code, 403)  # onglet admin fermé

    def test_an_opened_tab_gives_its_screens_only(self):
        data = self.grant(**{"tab:dashboard": True, "tab:planning": True})
        self.assertEqual(data["tabs"], ["dashboard", "planning"])
        self.assertEqual(self.client.get("/api/v1/dashboard/").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/trips/", {"all": "true"}).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/segment-fares/").status_code, 403)  # tarifs : pas ouvert
        self.assertEqual(self.client.get("/api/v1/auth/me/").json()["grants"]["tabs"], ["dashboard", "planning"])

    def test_team_and_roles_stay_admin_only(self):
        self.grant(**{tab: True for tab in ("tab:dashboard", "tab:billets", "tab:agence")}, **{"tab:equipe": True})
        self.assertEqual(self.client.get("/api/v1/users/").status_code, 403)
        response = self.client.post(f"/api/v1/users/{self.counter.pk}/grants/", {"changes": {"tab:troncons": True}}, format="json")
        self.assertEqual(response.status_code, 403)  # un agent ne se donne jamais de droits

    def test_a_removed_action_is_refused_with_a_clear_message(self):
        self.grant(**{"action:especes": False})
        response = self.sell()
        self.assertEqual(response.status_code, 403)
        self.assertIn("Encaisser en espèces", str(response.data))
        self.grant(**{"action:especes": True})
        self.assertEqual(self.sell(2).status_code, 201)

    def test_every_change_is_logged(self):
        self.grant(**{"tab:troncons": True, "action:vendre": False})
        self.grant(**{"tab:troncons": True})  # inchangé : pas de nouvelle ligne
        rows = list(StaffGrantChange.objects.order_by("changed_at").values_list("key", "allowed", "changed_by_id"))
        self.assertEqual(sorted(rows), sorted([("tab:troncons", True, self.admin.pk), ("action:vendre", False, self.admin.pk)]))
