from base64 import b64encode
import io
from PIL import Image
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

    # Create a pot with a real PNG photo (red) and verify updating it to a blue JPEG
    # actually regenerates the thumbnail returned by /api/files/<id>/thumbnail/
    buf_red = io.BytesIO()
    Image.new("RGB", (120, 120), (255, 0, 0)).save(buf_red, format="PNG")
    img_bytes_1 = buf_red.getvalue()

    buf_blue = io.BytesIO()
    Image.new("RGB", (120, 120), (0, 0, 255)).save(buf_blue, format="JPEG")
    img_bytes_2 = buf_blue.getvalue()

    pot_payload = models.Pots.post_payload(name="Pot with photo")
    pot_payload["photo_content"] = b64encode(img_bytes_1).decode("utf-8")
    pot_payload["photo_mime"] = "image/png"
    dict_pot = tests_helpers.client_post(self, self.client_authorized_1, "/api/pots/", pot_payload, status.HTTP_201_CREATED)
    self.assertIsNotNone(dict_pot["photo"])
    self.assertEqual(dict_pot["photo"]["size"], len(img_bytes_1))
    self.assertEqual(dict_pot["photo"]["mime"], "image/png")

    # Fetch initial thumbnail (triggers PreviewManager generation & caching)
    thumb_1 = tests_helpers.client_get(self, self.client_authorized_1, dict_pot["photo"]["url_thumbnail"], status.HTTP_200_OK)
    self.assertTrue(thumb_1.startswith("data:image/jpeg;base64,"))

    # Replace photo via PUT and verify thumbnail is regenerated (not stale PreviewManager cache)
    photo_obj = models.Files.objects.get(pk=dict_pot["photo"]["id"])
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

    thumb_2 = tests_helpers.client_get(self, self.client_authorized_1, dict_pot_updated["photo"]["url_thumbnail"], status.HTTP_200_OK)
    self.assertTrue(thumb_2.startswith("data:image/jpeg;base64,"))
    self.assertNotEqual(thumb_1, thumb_2)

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
