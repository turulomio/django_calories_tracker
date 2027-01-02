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

    
def test_recipes_links(self):             
    dict_recipe=tests_helpers.client_post(self, self.client_authorized_1, "/api/recipes/", models.Recipes.post_payload(), status.HTTP_201_CREATED)
    tests_helpers.common_tests_Private(self,  '/api/recipes_links/', models.RecipesLinks.post_payload(recipes=dict_recipe["url"]),  self.client_authorized_1, self.client_authorized_2, self.client_anonymous)
    
    
    tests_helpers.client_get(self, self.client_authorized_1, f"/api/recipes_links/?recipes={dict_recipe['url']}", status.HTTP_200_OK)
    tests_helpers.client_get(self, self.client_authorized_1, "/api/recipes_links/?recipes=rrrr", status.HTTP_200_OK)
    
    # Create recipe link with a real PNG image (red) and verify updating it to a blue JPEG
    # actually regenerates the thumbnail returned by /api/files/<id>/thumbnail/
    buf_red = io.BytesIO()
    Image.new("RGB", (120, 120), (255, 0, 0)).save(buf_red, format="PNG")
    img_bytes_1 = buf_red.getvalue()

    buf_blue = io.BytesIO()
    Image.new("RGB", (120, 120), (0, 0, 255)).save(buf_blue, format="JPEG")
    img_bytes_2 = buf_blue.getvalue()

    payload_with_img = models.RecipesLinks.post_payload(recipes=dict_recipe["url"])
    payload_with_img["content"] = b64encode(img_bytes_1).decode("utf-8")
    payload_with_img["mime"] = "image/png"
    dict_rl = tests_helpers.client_post(self, self.client_authorized_1, "/api/recipes_links/", payload_with_img, status.HTTP_201_CREATED)
    self.assertIsNotNone(dict_rl["files"])
    self.assertEqual(dict_rl["files"]["size"], len(img_bytes_1))
    self.assertEqual(dict_rl["files"]["mime"], "image/png")

    # Fetch initial thumbnail (triggers PreviewManager generation & caching)
    thumb_1 = tests_helpers.client_get(self, self.client_authorized_1, dict_rl["files"]["url_thumbnail"], status.HTTP_200_OK)
    self.assertTrue(thumb_1.startswith("data:image/jpeg;base64,"))

    # Replace the image via PUT and verify thumbnail is regenerated (not stale PreviewManager cache)
    file_obj = models.Files.objects.get(pk=dict_rl["files"]["id"])
    update_payload = models.RecipesLinks.post_payload(recipes=dict_recipe["url"], description="Updated image description")
    update_payload["content"] = b64encode(img_bytes_2).decode("utf-8")
    update_payload["mime"] = "image/jpeg"
    dict_rl_updated = tests_helpers.client_put(self, self.client_authorized_1, dict_rl["url"], update_payload, status.HTTP_200_OK)
    self.assertEqual(dict_rl_updated["files"]["id"], dict_rl["files"]["id"])
    self.assertEqual(dict_rl_updated["files"]["size"], len(img_bytes_2))
    self.assertEqual(dict_rl_updated["files"]["mime"], "image/jpeg")

    file_obj.refresh_from_db()
    self.assertEqual(bytes(file_obj.content), img_bytes_2)
    self.assertIsNone(file_obj.thumbnail)

    thumb_2 = tests_helpers.client_get(self, self.client_authorized_1, dict_rl_updated["files"]["url_thumbnail"], status.HTTP_200_OK)
    self.assertTrue(thumb_2.startswith("data:image/jpeg;base64,"))
    self.assertNotEqual(thumb_1, thumb_2)

    # Metadata-only PATCH (or empty content) must preserve existing image
    resp_patch = self.client_authorized_1.patch(dict_rl["url"], {"description": "Metadata only", "content": ""}, format="json")
    self.assertEqual(resp_patch.status_code, status.HTTP_200_OK)
    file_obj.refresh_from_db()
    self.assertEqual(bytes(file_obj.content), img_bytes_2)

    # Adding an image to a recipe link that initially had no file (using a data URL)
    dict_rl_no_file = tests_helpers.client_post(
        self,
        self.client_authorized_1,
        "/api/recipes_links/",
        models.RecipesLinks.post_payload(recipes=dict_recipe["url"], description="Initially no file"),
        status.HTTP_201_CREATED,
    )
    self.assertIsNone(dict_rl_no_file["files"])
    data_url = f"data:image/png;base64,{b64encode(img_bytes_1).decode('utf-8')}"
    resp_add_img = self.client_authorized_1.patch(dict_rl_no_file["url"], {"content": data_url}, format="json")
    self.assertEqual(resp_add_img.status_code, status.HTTP_200_OK)
    dict_rl_added = loads(resp_add_img.content)
    self.assertIsNotNone(dict_rl_added["files"])
    self.assertEqual(dict_rl_added["files"]["mime"], "image/png")
    self.assertEqual(dict_rl_added["files"]["size"], len(img_bytes_1))
