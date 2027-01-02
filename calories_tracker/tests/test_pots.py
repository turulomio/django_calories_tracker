from base64 import b64encode
from calories_tracker import models
from . import tests_helpers, CaloriesTrackerAPITestCase
from datetime import date, timedelta
from django.test import tag
from django.utils import timezone
from json import loads
from pydicts import lod
from rest_framework import status


tag, models

def test_pots(self):
    tests_helpers.common_tests_Private(self,  '/api/pots/', models.Pots.post_payload(),  self.client_authorized_1, self.client_authorized_2, self.client_anonymous)

    # Create a pot with an initial photo and verify updating the photo via PUT/PATCH
    img_bytes_1 = b"\x89PNG\r\n\x1a\npot_initial_image"
    img_bytes_2 = b"\xff\xd8\xff\xe0pot_updated_jpeg_image_longer"
    pot_payload = models.Pots.post_payload(name="Pot with photo")
    pot_payload["photo_content"] = b64encode(img_bytes_1).decode("utf-8")
    pot_payload["photo_mime"] = "image/png"
    dict_pot = tests_helpers.client_post(self, self.client_authorized_1, "/api/pots/", pot_payload, status.HTTP_201_CREATED)
    self.assertIsNotNone(dict_pot["photo"])
    self.assertEqual(dict_pot["photo"]["size"], len(img_bytes_1))
    self.assertEqual(dict_pot["photo"]["mime"], "image/png")

    # Seed cached thumbnail and replace photo via PUT
    photo_obj = models.Files.objects.get(pk=dict_pot["photo"]["id"])
    photo_obj.thumbnail = b"old_pot_thumb"
    photo_obj.save()

    pot_update = models.Pots.post_payload(name="Pot with updated photo")
    pot_update["photo_content"] = b64encode(img_bytes_2).decode("utf-8")
    pot_update["photo_mime"] = "image/jpeg"
    dict_pot_updated = tests_helpers.client_put(self, self.client_authorized_1, dict_pot["url"], pot_update, status.HTTP_200_OK)
    self.assertEqual(dict_pot_updated["photo"]["id"], dict_pot["photo"]["id"])
    self.assertEqual(dict_pot_updated["photo"]["size"], len(img_bytes_2))
    self.assertEqual(dict_pot_updated["photo"]["mime"], "image/jpeg")

    photo_obj.refresh_from_db()
    self.assertEqual(bytes(photo_obj.content), img_bytes_2)
    self.assertIsNone(photo_obj.thumbnail)

    # Metadata-only PATCH (or empty photo_content) must preserve existing photo
    resp_patch = self.client_authorized_1.patch(dict_pot["url"], {"name": "Pot metadata only", "photo_content": ""}, format="json")
    self.assertEqual(resp_patch.status_code, status.HTTP_200_OK)
    photo_obj.refresh_from_db()
    self.assertEqual(bytes(photo_obj.content), img_bytes_2)

    # Adding a photo to a pot that initially had no photo (using data URL)
    dict_pot_no_photo = tests_helpers.client_post(self, self.client_authorized_1, "/api/pots/", models.Pots.post_payload(name="Pot no photo"), status.HTTP_201_CREATED)
    self.assertIsNone(dict_pot_no_photo["photo"])
    data_url = f"data:image/png;base64,{b64encode(img_bytes_1).decode('utf-8')}"
    resp_add_photo = self.client_authorized_1.patch(dict_pot_no_photo["url"], {"photo_content": data_url}, format="json")
    self.assertEqual(resp_add_photo.status_code, status.HTTP_200_OK)
    dict_pot_added = loads(resp_add_photo.content)
    self.assertIsNotNone(dict_pot_added["photo"])
    self.assertEqual(dict_pot_added["photo"]["mime"], "image/png")
    self.assertEqual(dict_pot_added["photo"]["size"], len(img_bytes_1))
