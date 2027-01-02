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

    
def test_recipes_links(self):             
    dict_recipe=tests_helpers.client_post(self, self.client_authorized_1, "/api/recipes/", models.Recipes.post_payload(), status.HTTP_201_CREATED)
    tests_helpers.common_tests_Private(self,  '/api/recipes_links/', models.RecipesLinks.post_payload(recipes=dict_recipe["url"]),  self.client_authorized_1, self.client_authorized_2, self.client_anonymous)
    
    
    tests_helpers.client_get(self, self.client_authorized_1, f"/api/recipes_links/?recipes={dict_recipe['url']}", status.HTTP_200_OK)
    tests_helpers.client_get(self, self.client_authorized_1, "/api/recipes_links/?recipes=rrrr", status.HTTP_200_OK)
    
    # Create recipe link with an initial image and verify updating the image via PUT/PATCH
    img_bytes_1 = b"\x89PNG\r\n\x1a\ninitial_image_bytes"
    img_bytes_2 = b"\xff\xd8\xff\xe0updated_jpeg_image_bytes_longer"
    payload_with_img = models.RecipesLinks.post_payload(recipes=dict_recipe["url"])
    payload_with_img["content"] = b64encode(img_bytes_1).decode("utf-8")
    payload_with_img["mime"] = "image/png"
    dict_rl = tests_helpers.client_post(self, self.client_authorized_1, "/api/recipes_links/", payload_with_img, status.HTTP_201_CREATED)
    self.assertIsNotNone(dict_rl["files"])
    self.assertEqual(dict_rl["files"]["size"], len(img_bytes_1))
    self.assertEqual(dict_rl["files"]["mime"], "image/png")

    # Seed a cached thumbnail and replace the image via PUT
    file_obj = models.Files.objects.get(pk=dict_rl["files"]["id"])
    file_obj.thumbnail = b"old_cached_thumb"
    file_obj.save()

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
