"""Invitation du personnel : un compte client n'est jamais repris (il cède son adresse) ; un membre existant voit ses sessions fermées."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.core.models import StaffInvitation, User

ACCEPT = "/api/v1/auth/invite/accept/"
NEW = "TEST-nouveau-Mdp-42"
OLD = "TEST-ancien-Mdp-42"


class InvitationTakeoverTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.group, _ = Group.objects.get_or_create(name="Contrôleur")
        self.admin = User.objects.create_user(username="test_admin", password=OLD, role=User.Role.ADMIN)

    def invite(self, email):
        return StaffInvitation.objects.create(email=email, group=self.group, invited_by=self.admin)

    def test_client_account_is_never_turned_into_staff(self):
        client = User.objects.create_user(username="test_client", email="client.test@exemple.test", password=OLD, role=User.Role.CLIENT)
        invitation = self.invite("CLIENT.test@exemple.test")
        response = self.client.post(ACCEPT, {"token": str(invitation.token), "password": NEW}, format="json")
        self.assertEqual(response.status_code, 200, response.json())
        client.refresh_from_db()
        # Le compte client reste client, avec son mot de passe ; il a seulement cédé l'adresse.
        self.assertEqual((client.role, client.username, client.email, client.is_staff), (User.Role.CLIENT, "test_client", "", False))
        self.assertTrue(client.check_password(OLD))
        member = User.objects.get(email__iexact="client.test@exemple.test")
        self.assertNotEqual(member.pk, client.pk)
        self.assertEqual(member.role, User.Role.CONTROLLER)
        self.assertTrue(member.check_password(NEW))
        self.assertTrue(client.account_changes.filter(detail__contains="cédé").exists())

    def test_client_whose_login_is_the_address_keeps_his_account(self):
        client = User.objects.create_user(username="client.test@exemple.test", email="client.test@exemple.test", password=OLD, role=User.Role.CLIENT)
        invitation = self.invite("client.test@exemple.test")
        response = self.client.post(ACCEPT, {"token": str(invitation.token), "password": NEW}, format="json")
        self.assertEqual(response.status_code, 200, response.json())
        client.refresh_from_db()
        self.assertEqual((client.role, client.username), (User.Role.CLIENT, f"client-{client.pk}"))
        self.assertTrue(client.check_password(OLD))
        member = User.objects.get(username="client.test@exemple.test")
        self.assertEqual(member.role, User.Role.CONTROLLER)

    def test_admin_can_invite_a_client_address(self):
        User.objects.create_user(username="test_client", email="client.test@exemple.test", password=OLD, role=User.Role.CLIENT)
        self.client.force_authenticate(self.admin)
        response = self.client.post("/api/v1/staff-invitations/", {"email": "client.test@exemple.test", "role": "CONTROLLER"}, format="json")
        self.assertIn(response.status_code, (200, 201), response.data)
        self.assertEqual(User.objects.get(username="test_client").role, User.Role.CLIENT)

    def test_existing_staff_account_gets_its_sessions_closed(self):
        User.objects.create_user(username="ancien.test@exemple.test", email="ancien.test@exemple.test", password=OLD, role=User.Role.COUNTER, is_active=False)
        User.objects.filter(username="ancien.test@exemple.test").update(is_active=True)
        tokens = self.client.post("/api/v1/auth/token/", {"username": "ancien.test@exemple.test", "password": OLD}).json()
        invitation = self.invite("ancien.test@exemple.test")
        with patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(seconds=2)):
            response = self.client.post(ACCEPT, {"token": str(invitation.token), "password": NEW}, format="json")
        self.assertEqual(response.status_code, 200, response.json())
        member = User.objects.get(username="ancien.test@exemple.test")
        self.assertEqual(member.role, User.Role.CONTROLLER)
        self.assertTrue(member.check_password(NEW))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        self.assertEqual(self.client.get("/api/v1/auth/me/").status_code, 401)
