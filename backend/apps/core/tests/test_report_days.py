"""Billet valable 14 jours (décision d'Eddy du 13/12/2026) : valeur par défaut, réglable dans /admin."""
from django.test import TestCase

from apps.core.models import SystemSetting
from apps.core.sales_rules import TERMS_VERSIONS
from apps.core.ticket_reports import validity_days


class ReportDaysTests(TestCase):
    def test_fourteen_days_by_default_and_admin_setting_wins(self):
        self.assertEqual(validity_days(), 14)
        SystemSetting.objects.create(key="ticket_report_days", value=10)
        self.assertEqual(validity_days(), 10)

    def test_new_terms_version_accepted_old_ones_still_tolerated(self):
        self.assertEqual(TERMS_VERSIONS[-1], "2026-12-13")
        self.assertIn("2026-11-29-2", TERMS_VERSIONS)  # application déjà installée
