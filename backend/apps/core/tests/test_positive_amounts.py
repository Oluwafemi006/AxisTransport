from rest_framework.test import APITestCase

from apps.core.models import FareRule, Route, Vehicle

from .factories import build_operational_context


class PositiveAmountsTests(APITestCase):
    """Capacité et tarifs : zéro et négatif refusés par le serveur, vide accepté."""

    def setUp(self):
        self.client.force_authenticate(build_operational_context()["admin"])

    def vehicle(self, **data):
        return self.client.post("/api/v1/vehicles/", {"category": "RENTAL", "name": "TEST voiture", **data}, format="json")

    def test_negative_or_zero_refused(self):
        for key in ("capacity", "rental_daily_rate", "rental_daily_rate_with_driver"):
            for value in (-12, 0):
                response = self.vehicle(**{key: value})
                self.assertEqual(response.status_code, 400, (key, value, response.content))
        self.assertFalse(Vehicle.objects.filter(name="TEST voiture").exists())

    def test_empty_and_positive_accepted_then_negative_update_refused(self):
        self.assertEqual(self.vehicle(capacity=None, rental_daily_rate=None).status_code, 201)
        response = self.vehicle(capacity=4, rental_daily_rate=1000)
        self.assertEqual(response.status_code, 201, response.content)
        url = f"/api/v1/vehicles/{response.data['id']}/"
        self.assertEqual(self.client.patch(url, {"rental_daily_rate": -1}, format="json").status_code, 400)
        self.assertEqual(Vehicle.objects.get(pk=response.data["id"]).rental_daily_rate, 1000)

    def test_fare_rule_amount(self):
        data = {"name": "TEST tarif", "route": Route.objects.first().pk, "rule_type": FareRule.RuleType.STANDARD}
        for amount in (-5, 0):
            response = self.client.post("/api/v1/fare-rules/", {**data, "amount": amount}, format="json")
            self.assertEqual(response.status_code, 400)
            self.assertIn("amount", response.data)
