"""Photo de profil : chaque membre de l'agence gère la sienne ; jamais un client."""
import io
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APITestCase

from apps.core.models import User

PHOTO = "/api/v1/auth/me/photo/"


def image():
    buffer = io.BytesIO()
    Image.new("RGB", (20, 20)).save(buffer, format="PNG")
    return SimpleUploadedFile("TEST.png", buffer.getvalue(), content_type="image/png")


class StaffPhotoTests(APITestCase):
    def test_staff_add_and_remove_their_photo(self):
        agent = User.objects.create_user(username="test_photo", password="TEST-x", role=User.Role.COUNTER)
        self.client.force_authenticate(agent)
        with mock.patch("apps.core.views.upload_photo", return_value=("https://test.invalid/p.jpg", "TEST")) as upload:
            response = self.client.post(PHOTO, {"photo": image()}, format="multipart")
            self.assertEqual((response.status_code, response.json()["photo_url"]), (200, "https://test.invalid/p.jpg"))
            bad = SimpleUploadedFile("TEST.png", b"TEST pas une image", content_type="image/png")
            self.assertEqual(self.client.post(PHOTO, {"photo": bad}, format="multipart").status_code, 400)
            self.assertEqual(self.client.post(PHOTO, {}, format="multipart").status_code, 400)
        self.assertEqual(upload.call_count, 1)
        self.assertEqual(self.client.delete(PHOTO).json()["photo_url"], "")

    def test_client_cannot(self):
        client = User.objects.create_user(username="test_client_photo", password="TEST-x", role=User.Role.CLIENT)
        self.client.force_authenticate(client)
        self.assertEqual(self.client.post(PHOTO, {"photo": image()}, format="multipart").status_code, 403)
