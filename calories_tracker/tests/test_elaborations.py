from calories_tracker import models
from . import tests_helpers, CaloriesTrackerAPITestCase
from datetime import date, timedelta
from django.test import tag
from django.utils import timezone
from json import loads
from pydicts import lod
from rest_framework import status


tag, models

    
def test_elaborations(self):
    dict_recipes=tests_helpers.client_post(self, self.client_authorized_1, "/api/recipes/", models.Recipes.post_payload(), status.HTTP_201_CREATED)
    dict_products=tests_helpers.client_post(self, self.client_authorized_1, "/api/products/", models.Products.post_payload(), status.HTTP_201_CREATED)

    #Check all
    tests_helpers.common_tests_Private(self,  '/api/elaborations/', models.Elaborations.post_payload(dict_recipes["url"]),  self.client_authorized_1, self.client_authorized_2, self.client_anonymous)
    
    #Creates a new elaboration
    dict_elaborations=tests_helpers.client_post(self, self.client_authorized_1, "/api/elaborations/", models.Elaborations.post_payload(dict_recipes["url"]), status.HTTP_201_CREATED)
    self.assertIsInstance(dict_elaborations["final_amount"], float)
    dict_epi=tests_helpers.client_post(self, self.client_authorized_1,  '/api/elaborationsproductsinthrough/', models.ElaborationsProductsInThrough.post_payload(elaborations=dict_elaborations["url"], products=dict_products["url"]),  status.HTTP_201_CREATED)
    self.assertIsInstance(dict_epi["amount"], float)
    self.assertIsInstance(dict_epi["final_grams"], float)
    tests_helpers.client_post(self, self.client_authorized_1,  '/api/elaborations_containers/', models.ElaborationsContainers.post_payload(elaborations=dict_elaborations["url"]),  status.HTTP_201_CREATED)

    # Check recipe last update has changed upter post
    dict_recipes_before=tests_helpers.client_get(self, self.client_authorized_1, dict_recipes["url"], status.HTTP_200_OK)
    tests_helpers.client_post(self, self.client_authorized_1, "/api/elaborations/", models.Elaborations.post_payload(recipes=dict_recipes["url"]), status.HTTP_201_CREATED)
    dict_recipes_after=tests_helpers.client_get(self, self.client_authorized_1, dict_recipes["url"], status.HTTP_200_OK)
    self.assertNotEqual(dict_recipes_before["last"], dict_recipes_after["last"])  

    # Automatic elaboration: verify all amount fields are returned as float
    dict_auto=tests_helpers.client_post(self, self.client_authorized_1, dict_elaborations["url"]+ "create_automatic_elaboration/", {"diners":8}, status.HTTP_200_OK)
    self.assertIsInstance(dict_auto["final_amount"], float)
    self.assertGreater(len(dict_auto["elaborations_products_in"]), 0)
    for pi in dict_auto["elaborations_products_in"]:
        self.assertIsInstance(pi["amount"], float)
        self.assertIsInstance(pi["final_grams"], float)

    # Empty request automatic elaboration
    tests_helpers.client_post(self, self.client_authorized_1, dict_elaborations["url"]+ "create_automatic_elaboration/", {}, status.HTTP_400_BAD_REQUEST)

    # Other user request automatic elaboration
    tests_helpers.client_post(self, self.client_authorized_2, dict_elaborations["url"]+ "create_automatic_elaboration/", {"diners":10}, status.HTTP_404_NOT_FOUND)
    
    # Creates elaborated product from elaboration: verify all amount fields are returned as float and linked to recipe
    dict_ep_created=tests_helpers.client_post(self, self.client_authorized_1, dict_elaborations["url"]+ "create_elaborated_product/", {"diners":8}, status.HTTP_200_OK)
    self.assertEqual(dict_ep_created["elaborated_product"]["recipes"], dict_recipes["url"])
    self.assertIsInstance(dict_ep_created["elaborated_product"]["final_amount"], float)
    self.assertIsInstance(dict_ep_created["elaborated_product"]["calories"], float)
    self.assertGreater(len(dict_ep_created["elaborated_product"]["products_in"]), 0)
    for pi in dict_ep_created["elaborated_product"]["products_in"]:
        self.assertIsInstance(pi["amount"], float)
    self.assertIsInstance(dict_ep_created["product"]["amount"], float)
    self.assertIsInstance(dict_ep_created["product"]["calories"], float)

    # Verify reverse relationship on Recipe exposes the created elaborated product URL
    dict_recipe_with_ep=tests_helpers.client_get(self, self.client_authorized_1, dict_recipes["url"], status.HTTP_200_OK)
    self.assertIn(dict_ep_created["elaborated_product"]["url"], dict_recipe_with_ep["elaborated_products"])

    # Set elaboration text: verify amounts remain float
    dict_text=tests_helpers.client_post(self, self.client_authorized_1, dict_elaborations["url"]+ "set_elaboration_text/", {"text": "Mix and cook"}, status.HTTP_200_OK)
    self.assertIsInstance(dict_text["final_amount"], float)
    for pi in dict_text["elaborations_products_in"]:
        self.assertIsInstance(pi["amount"], float)
        self.assertIsInstance(pi["final_grams"], float)

    tests_helpers.client_post(self, self.client_authorized_2, dict_elaborations["url"]+ "create_elaborated_product/", {"diners":10}, status.HTTP_404_NOT_FOUND)     
