from calories_tracker import models
from . import tests_helpers, CaloriesTrackerAPITestCase
from datetime import date, timedelta
from django.test import tag
from django.utils import timezone
from json import loads
from pydicts import lod
from rest_framework import status


tag, models

def test_elaborated_products(self):
    # Due to elaborated_products DELETE is not standard due to it doesn't return HTTP_204_NOT_CONTENT y RuntimeError
    # common_tests_PrivateCatalog code manually
    # START OF COPIED METHOD
    ### TEST OF CLIENT_AUTHENTICATED_1
    apitestclass=self
    client_authenticated_1=self.client_authorized_1
    client_authenticated_2=self.client_authorized_2
    client_anonymous=self.client_anonymous
    post_url="/api/elaborated_products/"
    post_payload=models.ElaboratedProducts.post_payload()
    ### ALWAYS ONE REGISTER TO TEST FALBACK ID
    dict_post=tests_helpers.client_post(apitestclass, client_authenticated_1, post_url, post_payload, status.HTTP_201_CREATED)
    self.assertIsInstance(dict_post["final_amount"], float)

    # Verify creating an elaborated product with nested products_in returns amounts as float
    dict_product=tests_helpers.client_post(apitestclass, client_authenticated_1, "/api/products/", models.Products.post_payload(), status.HTTP_201_CREATED)
    self.assertIsInstance(dict_product["amount"], float)
    nested_payload=models.ElaboratedProducts.post_payload()
    nested_payload["products_in"]=[{"products": dict_product["url"], "amount": 250.5}]
    dict_ep_nested=tests_helpers.client_post(apitestclass, client_authenticated_1, post_url, nested_payload, status.HTTP_201_CREATED)
    self.assertIsInstance(dict_ep_nested["final_amount"], float)
    self.assertEqual(len(dict_ep_nested["products_in"]), 1)
    self.assertIsInstance(dict_ep_nested["products_in"][0]["amount"], float)
    self.assertIsInstance(dict_ep_nested["calories"], float)

    # Verify relationship between Recipes and ElaboratedProducts (link, filter, merge, and SET_NULL on delete)
    dict_recipe_1=tests_helpers.client_post(apitestclass, client_authenticated_1, "/api/recipes/", models.Recipes.post_payload(name="Recipe EP Link 1"), status.HTTP_201_CREATED)
    dict_recipe_2=tests_helpers.client_post(apitestclass, client_authenticated_1, "/api/recipes/", models.Recipes.post_payload(name="Recipe EP Link 2"), status.HTTP_201_CREATED)
    dict_ep_linked=tests_helpers.client_post(
        apitestclass,
        client_authenticated_1,
        post_url,
        models.ElaboratedProducts.post_payload(name="EP Linked to Recipe 2", recipes=dict_recipe_2["url"]),
        status.HTTP_201_CREATED,
    )
    self.assertEqual(dict_ep_linked["recipes"], dict_recipe_2["url"])

    # Filter elaborated_products by ?recipes=<url>
    filtered_eps=tests_helpers.client_get(apitestclass, client_authenticated_1, f"{post_url}?recipes={dict_recipe_2['url']}", status.HTTP_200_OK)
    self.assertEqual([ep["url"] for ep in filtered_eps], [dict_ep_linked["url"]])

    # Merge recipe_2 into recipe_1: elaborated product should be reassigned to recipe_1
    merged_recipe=tests_helpers.client_post(
        apitestclass,
        client_authenticated_1,
        f"{dict_recipe_1['url']}merge/",
        {"recipes": [dict_recipe_2["url"]]},
        status.HTTP_200_OK,
    )
    self.assertIn(dict_ep_linked["url"], merged_recipe["elaborated_products"])
    dict_ep_after_merge=tests_helpers.client_get(apitestclass, client_authenticated_1, dict_ep_linked["url"], status.HTTP_200_OK)
    self.assertEqual(dict_ep_after_merge["recipes"], dict_recipe_1["url"])

    # Delete recipe_1: elaborated product survives with recipes=None (SET_NULL)
    tests_helpers.client_delete(apitestclass, client_authenticated_1, dict_recipe_1["url"], {}, status.HTTP_204_NO_CONTENT)
    dict_ep_after_delete=tests_helpers.client_get(apitestclass, client_authenticated_1, dict_ep_linked["url"], status.HTTP_200_OK)
    self.assertIsNone(dict_ep_after_delete["recipes"])

    # Verify PATCH assigning a recipe to an existing elaborated product preserves products_in IDs,
    # and PATCH updating products_in updates existing rows in place instead of deleting/recreating them
    dict_recipe_3=tests_helpers.client_post(apitestclass, client_authenticated_1, "/api/recipes/", models.Recipes.post_payload(name="Recipe Late Assign"), status.HTTP_201_CREATED)
    orig_pi_id=dict_ep_nested["products_in"][0]["id"]
    resp_patched_recipe=client_authenticated_1.patch(
        dict_ep_nested["url"],
        {"recipes": dict_recipe_3["url"]},
        format="json",
    )
    self.assertEqual(resp_patched_recipe.status_code, status.HTTP_200_OK)
    dict_ep_patched_recipe=loads(resp_patched_recipe.content)
    self.assertEqual(dict_ep_patched_recipe["recipes"], dict_recipe_3["url"])
    self.assertEqual(len(dict_ep_patched_recipe["products_in"]), 1)
    self.assertEqual(dict_ep_patched_recipe["products_in"][0]["id"], orig_pi_id)
    self.assertEqual(dict_ep_patched_recipe["products_in"][0]["amount"], 250.5)

    resp_patched_pi=client_authenticated_1.patch(
        dict_ep_nested["url"],
        {"products_in": [{"id": orig_pi_id, "products": dict_product["url"], "amount": 500.25}]},
        format="json",
    )
    self.assertEqual(resp_patched_pi.status_code, status.HTTP_200_OK)
    dict_ep_patched_pi=loads(resp_patched_pi.content)
    self.assertEqual(len(dict_ep_patched_pi["products_in"]), 1)
    self.assertEqual(dict_ep_patched_pi["products_in"][0]["id"], orig_pi_id)
    self.assertEqual(dict_ep_patched_pi["products_in"][0]["amount"], 500.25)
    
    ### TEST OF CLIENT_AUTHENTICATED_1
    tests_helpers.common_actions_tests(apitestclass, client_authenticated_1, post_url, post_payload, dict_post["id"], 
        post=status.HTTP_201_CREATED, 
        get=status.HTTP_200_OK, 
        list=status.HTTP_200_OK, 
        put=status.HTTP_200_OK, 
        patch=status.HTTP_200_OK, 
        delete=status.HTTP_200_OK
    )

    # 1 creates and 2 cant get
    r1=client_authenticated_1.post(post_url, post_payload, format="json")
    apitestclass.assertEqual(r1.status_code, status.HTTP_201_CREATED, f"{post_url}, {r1.content}")
    r1_id=loads(r1.content)["id"]

    hlu_id_r1=tests_helpers.hlu(post_url,r1_id)
    
    r=client_authenticated_2.get(hlu_id_r1)
    apitestclass.assertEqual(r.status_code, status.HTTP_404_NOT_FOUND, f"{post_url}, {r.content}. Client2 can access Client1 post")

    ### TEST OF CLIENT_ANONYMOUS
    tests_helpers.common_actions_tests(apitestclass, client_anonymous, post_url, post_payload, dict_post["id"], 
        post=status.HTTP_401_UNAUTHORIZED, 
        get=status.HTTP_401_UNAUTHORIZED, 
        list=status.HTTP_401_UNAUTHORIZED, 
        put=status.HTTP_401_UNAUTHORIZED, 
        patch=status.HTTP_401_UNAUTHORIZED, 
        delete=status.HTTP_401_UNAUTHORIZED
    )     

    # END OF COPIED METHOD
