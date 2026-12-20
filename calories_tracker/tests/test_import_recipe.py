"""
Unit tests for Ollama recipe import and automatic elaboration generation.
"""

import contextlib
from decimal import Decimal
import io
import json
import urllib.error
from unittest.mock import MagicMock, patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from calories_tracker import models
from calories_tracker.management.commands.import_recipe import (
    OllamaClient,
    ProductMatcher,
    RecipeImporter,
    RecipeTextExtractor,
    YouTubeHelper,
)


def test_ollama_client_parse_json(self):
    """
    Test JSON parsing logic of OllamaClient with plain, markdown-fenced, trailing commas, unescaped newlines, and truncated responses.
    """
    client = OllamaClient()

    # Clean JSON
    res = client._parse_json_response('{"name": "Tortilla", "diners": 4}')
    self.assertEqual(res["name"], "Tortilla")
    self.assertEqual(res["diners"], 4)

    # Markdown fenced JSON
    res_fenced = client._parse_json_response('```json\n{"name": "Tortilla", "diners": 4}\n```')
    self.assertEqual(res_fenced["name"], "Tortilla")
    self.assertEqual(res_fenced["diners"], 4)

    # JSON with surrounding text
    res_surrounded = client._parse_json_response('Here is the recipe:\n{"name": "Tortilla", "diners": 4}\nEnjoy!')
    self.assertEqual(res_surrounded["name"], "Tortilla")

    # JSON with trailing commas
    res_trailing = client._parse_json_response('{"name": "Tortilla con cebolla", "diners": 4, "categories": ["Eggs",],}')
    self.assertEqual(res_trailing["name"], "Tortilla con cebolla")

    # JSON with unescaped newlines in steps string
    raw_newlines = '{\n"name": "Tortilla Newline",\n"steps": "Paso 1:\nBatir huevos\nPaso 2:\nFreír patatas",\n"diners": 2\n}'
    res_newlines = client._parse_json_response(raw_newlines)
    self.assertEqual(res_newlines["name"], "Tortilla Newline")
    self.assertEqual(res_newlines["diners"], 2)

    # Truncated JSON recovery
    truncated = '{"name": "Bizcocho Truncado", "diners": 6, "ingredients": [{"name": "Harina", "amount": 250, "unit": "g"}]'
    res_truncated = client._parse_json_response(truncated)
    self.assertEqual(res_truncated["name"], "Bizcocho Truncado")
    self.assertEqual(res_truncated["diners"], 6)

    # Malformed text recovered via fallback extractor
    malformed_text = 'Result of LLM analysis: "name": "Guiso Recuperado", "food_type": "Meat", "diners": 5, "steps": "Cocinar a fuego lento."'
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        with patch("calories_tracker.management.commands.import_recipe.logger.warning"):
            res_fallback = client._parse_json_response(malformed_text)
    self.assertEqual(res_fallback["name"], "Guiso Recuperado")
    self.assertEqual(res_fallback["diners"], 5)


def test_recipe_text_extractor_html(self):
    """
    Test HTML text and title extraction.
    """
    sample_html = b"""
    <html>
        <head><title>Receta de Pollo al Horno</title></head>
        <body>
            <h1>Pollo al Horno</h1>
            <p>Ingredientes: 500g de pollo, 2 patatas.</p>
            <script>console.log("ignore");</script>
        </body>
    </html>
    """
    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_response = MagicMock()
        mock_response.read.return_value = sample_html
        mock_response.headers.get_content_charset.return_value = "utf-8"
        mock_urlopen.return_value.__enter__.return_value = mock_response

        with contextlib.redirect_stdout(io.StringIO()):
            text, title = RecipeTextExtractor.extract_from_url("http://example.com/recipe")
        self.assertEqual(title, "Receta de Pollo al Horno")
        self.assertIn("Pollo al Horno", text)
        self.assertIn("500g de pollo", text)
        self.assertNotIn("console.log", text)


def test_recipe_importer_save_and_automatic_elaboration(self):
    """
    Test saving parsed recipe and creating automatic elaboration with products and text.
    """
    importer = RecipeImporter()

    recipe_data = {
        "name": "Pollo con Patatas Test",
        "comment": "Receta deliciosa para toda la familia",
        "food_type": "Meat",
        "categories": ["Chicken", "NonExistentCategoryTest"],
        "diners": 4,
        "ingredients": [
            {
                "name": "Pechuga de pollo test",
                "amount": 500,
                "unit": "g",
                "comment": "cortada en tiras",
            },
            {
                "name": "Aceite de oliva test",
                "amount": 2,
                "unit": "tbsp",
                "comment": "virgen extra",
            },
        ],
        "steps": "1. Cortar Pechuga de pollo test.\n2. Añadir Aceite de oliva test y hornear a 180C durante 30 minutos.",
    }

    # Create one existing product in DB, leave the second one non-existent
    existing_product = models.Products.objects.create(
        name="Pechuga de pollo test",
        amount=Decimal("100.000"),
        calories=Decimal("110.000"),
        food_types=models.FoodTypes.objects.first(),
        glutenfree=False,
        obsolete=False,
        user=self.user_authorized_1,
    )

    # 1. Save recipe with URL link and 2. Create automatic elaboration
    with contextlib.redirect_stdout(io.StringIO()):
        recipe = importer.save_recipe(
            recipe_data=recipe_data,
            user=self.user_authorized_1,
            source_url="https://recetas.test/pollo-patatas",
        )
        elaboration = importer.create_automatic_elaboration(
            recipe=recipe,
            recipe_data=recipe_data,
            user=self.user_authorized_1,
        )

    self.assertIsNotNone(elaboration.id)
    self.assertEqual(elaboration.diners, 4)
    self.assertFalse(elaboration.automatic)

    # Check products in through: only existing product was added (count == 1)
    through_items = models.ElaborationsProductsInThrough.objects.filter(elaborations=elaboration)
    self.assertEqual(through_items.count(), 1)
    self.assertEqual(through_items.first().products, existing_product)

    # Verify placeholder product for non-existing ingredient was NOT created in DB
    self.assertFalse(models.Products.objects.filter(name="Aceite de oliva test").exists())

    # Check elaboration text
    self.assertTrue(hasattr(elaboration, "elaborations_texts"))
    elaboration_text = elaboration.elaborations_texts.text
    self.assertIn("mention_ingredients", elaboration_text)
    self.assertTrue("Generado por IA" in elaboration_text or "Generated by AI" in elaboration_text)


def test_management_command_import_recipe(self):
    """
    Test import_recipe management command with mocked Ollama and URL extraction.
    """
    mock_recipe_json = {
        "name": "Sopa de Verduras Command Test",
        "comment": "Sopa casera saludable",
        "food_type": "Vegetables",
        "categories": ["Vegetables", "Soups and creams"],
        "diners": 2,
        "ingredients": [
            {
                "name": "Zanahoria test command",
                "amount": 200,
                "unit": "g",
                "comment": "picada",
            }
        ],
        "steps": "Hervir Zanahoria test command durante 20 minutos.",
    }

    with patch.object(RecipeTextExtractor, "extract_from_url", return_value=("Texto de prueba", "Título")):
        with patch.object(OllamaClient, "generate", return_value=mock_recipe_json):
            out = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()):
                call_command(
                    "import_recipe",
                    url="https://example.com/sopa",
                    username="authorized_1",
                    stdout=out,
                )

    recipe = models.Recipes.objects.filter(name__icontains="Sopa de Verduras Command Test").first()
    self.assertIsNotNone(recipe)
    self.assertTrue("Generado por IA" in recipe.name or "Generated by AI" in recipe.name)
    self.assertEqual(recipe.recipes_links.count(), 1)
    self.assertEqual(recipe.elaborations.count(), 1)
    elaboration = recipe.elaborations.first()
    self.assertEqual(elaboration.diners, 2)


def test_youtube_helper_and_main_photo(self):
    """
    Test YouTube URL parsing and automatic thumbnail extraction as Main Photo.
    """
    # Test ID extraction
    yt_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    video_id = YouTubeHelper.get_video_id(yt_url)
    self.assertEqual(video_id, "dQw4w9WgXcQ")

    short_url = "https://youtu.be/dQw4w9WgXcQ"
    self.assertEqual(YouTubeHelper.get_video_id(short_url), "dQw4w9WgXcQ")

    importer = RecipeImporter()
    mock_recipe_data = {
        "name": "Paella Valenciana Video Test",
        "comment": "Receta en video",
        "food_type": "Homemade food",
        "categories": ["Rice"],
        "diners": 4,
        "ingredients": [],
        "steps": "Seguir pasos del video",
    }

    mock_image_bytes = b"\xff\xd8\xff\xe0" + b"\x00" * 2000

    with patch.object(YouTubeHelper, "fetch_thumbnail", return_value=(mock_image_bytes, "image/jpeg")):
        with contextlib.redirect_stdout(io.StringIO()):
            recipe = importer.save_recipe(
                recipe_data=mock_recipe_data,
                user=self.user_authorized_1,
                source_url=yt_url,
            )

    # Should have 2 links: Video link (pk=1) and Main photo (pk=7)
    self.assertEqual(recipe.recipes_links.count(), 2)

    video_link = recipe.recipes_links.filter(link=yt_url).first()
    self.assertIsNotNone(video_link)
    self.assertEqual(video_link.type.id, 1)

    photo_link = recipe.recipes_links.filter(type__id=models.eRecipeLink.MainPhoto).first()
    self.assertIsNotNone(photo_link)
    self.assertIsNotNone(photo_link.files)
    self.assertEqual(bytes(photo_link.files.content), mock_image_bytes)


def test_youtube_full_data_and_audio_extraction(self):
    """
    Test extraction of full YouTube context (metadata, transcripts, audio) and passing to Ollama.
    """
    # Test clean_vtt helper
    vtt_sample = (
        "WEBVTT\n"
        "Kind: captions\n"
        "Language: es\n\n"
        "00:00:01.000 --> 00:00:04.000\n"
        "<c>Bienvenidos</c> a la receta de paella\n\n"
        "00:00:04.000 --> 00:00:07.000\n"
        "Añadimos 400 gramos de arroz\n"
    )
    cleaned = YouTubeHelper.clean_vtt(vtt_sample)
    self.assertEqual(cleaned, "Bienvenidos a la receta de paella Añadimos 400 gramos de arroz")

    # Test import_recipe workflow with YouTube data and audio
    importer = RecipeImporter()
    mock_yt_data = {
        "title": "Receta Paella Marinera",
        "description": "Ingredientes y pasos de la paella marinera",
        "transcript": "Bienvenidos a la receta de paella. Añadimos 400 gramos de arroz y marisco.",
        "combined_text": "Title: Receta Paella Marinera\n\nDescription:\nIngredientes...\n\nTranscript:\nBienvenidos...",
        "audio_base64": "bW9ja19hdWRpb19kYXRh",
    }
    mock_recipe_json = {
        "name": "Paella Marinera YouTube",
        "comment": "Paella marinera tradicional con marisco",
        "food_type": "Fish",
        "categories": ["Rice", "Fish"],
        "diners": 4,
        "ingredients": [
            {
                "name": "Arroz bomba test",
                "amount": 400,
                "unit": "g",
                "comment": "para paella",
            }
        ],
        "steps": "1. Sofreír marisco.\n2. Añadir arroz y caldo.",
    }

    with patch.object(YouTubeHelper, "extract_full_youtube_data", return_value=mock_yt_data):
        with patch.object(YouTubeHelper, "fetch_thumbnail", return_value=(b"thumbnail_bytes", "image/jpeg")):
            with patch.object(OllamaClient, "generate", return_value=mock_recipe_json) as mock_generate:
                with contextlib.redirect_stdout(io.StringIO()):
                    recipe, elaboration = importer.import_recipe(
                        url="https://www.youtube.com/watch?v=mockvideoid",
                        user=self.user_authorized_1,
                    )

                # Verify audio_base64 was forwarded to OllamaClient
                mock_generate.assert_called_once()
                call_kwargs = mock_generate.call_args[1]
                self.assertEqual(call_kwargs.get("audio_base64"), "bW9ja19hdWRpb19kYXRh")

    self.assertIsNotNone(recipe)
    self.assertIn("Paella Marinera YouTube", recipe.name)
    self.assertTrue("Generado por IA" in recipe.name or "Generated by AI" in recipe.name)
    self.assertIsNotNone(elaboration)
    self.assertFalse(elaboration.automatic)


def test_recipe_import_with_custom_locale(self):
    """
    Test recipe importing and management command with custom locale options ('en' and 'es').
    """
    mock_recipe_json = {
        "name": "Apple Pie Test",
        "comment": "Classic homemade dessert",
        "food_type": "Dessert",
        "categories": ["Dessert"],
        "diners": 6,
        "ingredients": [],
        "steps": "1. Bake apple pie.",
    }

    with patch.object(RecipeTextExtractor, "extract_from_url", return_value=("Apple pie recipe text", "Apple Pie")):
        with patch.object(OllamaClient, "generate", return_value=mock_recipe_json):
            out = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()):
                call_command(
                    "import_recipe",
                    url="https://example.com/apple-pie",
                    username="authorized_1",
                    locale="en",
                    stdout=out,
                )

    recipe = models.Recipes.objects.filter(name__icontains="Apple Pie Test").first()
    self.assertIsNotNone(recipe)
    self.assertIn("Generated by AI", recipe.name)


def test_recipe_importer_only_matches_target_user_products(self):
    """
    Test that recipe ingredient product resolution strictly checks the target user's products,
    and never links products belonging to another user.
    """
    importer = RecipeImporter()

    # Product owned by user_authorized_1
    prod_user1 = models.Products.objects.create(
        name="Harina de trigo user1",
        amount=Decimal("100.000"),
        calories=Decimal("350.000"),
        food_types=models.FoodTypes.objects.first(),
        glutenfree=False,
        obsolete=False,
        user=self.user_authorized_1,
    )

    # Product owned by user_authorized_2 with same/similar ingredient name
    prod_user2 = models.Products.objects.create(
        name="Leche entera user2",
        amount=Decimal("100.000"),
        calories=Decimal("60.000"),
        food_types=models.FoodTypes.objects.first(),
        glutenfree=False,
        obsolete=False,
        user=self.user_authorized_2,
    )

    recipe = models.Recipes.objects.create(
        name="Bizcocho Test",
        food_types=models.FoodTypes.objects.first(),
        obsolete=False,
        user=self.user_authorized_1,
        guests=False,
        soon=False,
    )

    recipe_data = {
        "name": "Bizcocho Test",
        "diners": 4,
        "ingredients": [
            {
                "name": "Harina de trigo user1",
                "amount": 250,
                "unit": "g",
            },
            {
                "name": "Leche entera user2",
                "amount": 200,
                "unit": "ml",
            },
            {
                "name": "Azúcar no existente",
                "amount": 100,
                "unit": "g",
            },
        ],
        "steps": "Mezclar ingredientes y hornear.",
    }

    # When user_authorized_1 creates elaboration:
    # 1. "Harina de trigo user1" should be added (exists for user1)
    # 2. "Leche entera user2" should NOT be added (exists only for user2, not user1)
    # 3. "Azúcar no existente" should NOT be added (does not exist for anyone)
    with contextlib.redirect_stdout(io.StringIO()):
        elaboration = importer.create_automatic_elaboration(
            recipe=recipe,
            recipe_data=recipe_data,
            user=self.user_authorized_1,
        )

    through_items = models.ElaborationsProductsInThrough.objects.filter(elaborations=elaboration)
    self.assertEqual(through_items.count(), 1)
    self.assertEqual(through_items.first().products, prod_user1)
    self.assertFalse(through_items.filter(products=prod_user2).exists())


def test_recipe_import_atomic_rollback_on_failure(self):
    """
    Test that import_recipe is atomic: if an exception occurs during elaboration creation,
    all previously inserted objects (Recipe, RecipesLinks, Files) are rolled back.
    """
    importer = RecipeImporter()
    mock_recipe_json = {
        "name": "Receta Fallida Rollback Test",
        "comment": "Prueba de atomicidad",
        "food_type": "Dessert",
        "categories": ["Dessert"],
        "diners": 4,
        "ingredients": [],
        "steps": "Paso 1.",
    }

    initial_recipes_count = models.Recipes.objects.count()
    initial_links_count = models.RecipesLinks.objects.count()

    with patch.object(RecipeTextExtractor, "extract_from_url", return_value=("Texto receta", "Receta")):
        with patch.object(OllamaClient, "generate", return_value=mock_recipe_json):
            # Mock create_automatic_elaboration to simulate unexpected error after recipe and links were created
            with patch.object(
                importer,
                "create_automatic_elaboration",
                side_effect=RuntimeError("Simulated database failure during elaboration"),
            ):
                with self.assertRaises(RuntimeError):
                    with contextlib.redirect_stdout(io.StringIO()):
                        importer.import_recipe(
                            url="https://example.com/rollback-test",
                            user=self.user_authorized_1,
                        )

    # Verify atomic rollback: no Recipe or RecipesLinks remain in the database
    self.assertEqual(models.Recipes.objects.count(), initial_recipes_count)
    self.assertEqual(models.RecipesLinks.objects.count(), initial_links_count)
    self.assertFalse(models.Recipes.objects.filter(name__icontains="Receta Fallida Rollback Test").exists())


def test_product_matcher_heuristics(self):
    """
    Test ProductMatcher confidence calculations, modifier conflict detection, and false positive prevention.
    """
    # 1. Exact and normalized matches
    score_exact = ProductMatcher.calculate_confidence("Pechuga de pollo", "Pechuga de pollo")
    self.assertEqual(score_exact, 1.0)

    score_norm = ProductMatcher.calculate_confidence("Aceite de oliva virgen extra", "aceite de oliva vírgen extra")
    self.assertGreaterEqual(score_norm, 0.98)

    score_plural = ProductMatcher.calculate_confidence("Huevos frescos", "Huevo")
    self.assertGreaterEqual(score_plural, 0.90)

    # 2. Conflicting modifiers must produce score 0.0
    score_conflict_oil = ProductMatcher.calculate_confidence("Aceite de oliva", "Aceite de girasol")
    self.assertEqual(score_conflict_oil, 0.0)

    score_conflict_wine = ProductMatcher.calculate_confidence("Vino blanco", "Vino tinto")
    self.assertEqual(score_conflict_wine, 0.0)

    score_conflict_milk = ProductMatcher.calculate_confidence("Leche desnatada", "Leche entera")
    self.assertEqual(score_conflict_milk, 0.0)

    score_conflict_flour = ProductMatcher.calculate_confidence("Harina de trigo", "Harina de avena")
    self.assertEqual(score_conflict_flour, 0.0)

    # 3. Substrings with low similarity must be rejected (score < get_confidence_threshold())
    threshold = ProductMatcher.get_confidence_threshold()
    self.assertEqual(threshold, 0.75)

    score_sal = ProductMatcher.calculate_confidence("Sal", "Salmón")
    self.assertLess(score_sal, threshold)

    score_ajo = ProductMatcher.calculate_confidence("Ajo", "Majo")
    self.assertLess(score_ajo, threshold)

    # 4. Parenthesized brands and culinary preparation stopwords
    score_brand = ProductMatcher.calculate_confidence("Leche entera", "Leche entera (Hacendado)")
    self.assertGreaterEqual(score_brand, 0.95)

    score_prep = ProductMatcher.calculate_confidence("Cebolla picada finamente", "Cebolla")
    self.assertGreaterEqual(score_prep, 0.90)

    score_garlic = ProductMatcher.calculate_confidence("3 dientes de ajo pelados", "Ajo")
    self.assertGreaterEqual(score_garlic, 0.82)

    # 5. find_best_product with setting threshold
    mock_prod = MagicMock()
    mock_prod.name = "Pechuga de pollo"
    found_prod, conf, cand = ProductMatcher.find_best_product("Pechuga de pollo", [mock_prod])
    self.assertEqual(found_prod, mock_prod)
    self.assertEqual(cand, mock_prod)
    self.assertGreaterEqual(conf, 0.75)


def test_ollama_client_timeout_configuration(self):
    """
    Test OllamaClient default timeout, custom timeout overrides, validation, and timeout error messages.
    """
    # Default timeout should be increased to 600s
    default_client = OllamaClient()
    self.assertEqual(default_client.timeout, 600)
    self.assertFalse(default_client.show_reasoning)

    # Invalid timeout values must raise ValueError
    with self.assertRaises(ValueError):
        OllamaClient(timeout=0)
    with self.assertRaises(ValueError):
        OllamaClient(timeout=-10)

    # Custom timeout passed to urlopen
    custom_client = OllamaClient(timeout=900)
    self.assertEqual(custom_client.timeout, 900)

    mock_response = MagicMock()
    mock_response.read.return_value = json.dumps({"response": '{"name": "Gazpacho", "diners": 4}'}).encode("utf-8")

    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.return_value.__enter__.return_value = mock_response
        result = custom_client.generate("Extract recipe")
        self.assertEqual(result["name"], "Gazpacho")
        self.assertEqual(mock_urlopen.call_args[1]["timeout"], 900)

        # Per-call timeout override
        custom_client.generate("Extract recipe", timeout=1200)
        self.assertEqual(mock_urlopen.call_args[1]["timeout"], 1200)

    # TimeoutError raises descriptive RuntimeError referencing --timeout
    with patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
        with self.assertRaises(RuntimeError) as ctx:
            custom_client.generate("Extract recipe", timeout=450)
        self.assertIn("450s", str(ctx.exception))
        self.assertIn("--timeout", str(ctx.exception))


def test_ollama_client_show_reasoning_streaming(self):
    """
    Test OllamaClient streaming mode when show_reasoning=True prints sent prompts, thinking, and response live to console.
    """
    stream_lines = [
        json.dumps({"thinking": "Analizando ingredientes... ", "response": "", "done": False}).encode("utf-8") + b"\n",
        json.dumps({"thinking": "Calculando raciones.", "response": "", "done": False}).encode("utf-8") + b"\n",
        json.dumps({"thinking": "", "response": '{"name": "Lentejas", ', "done": False}).encode("utf-8") + b"\n",
        json.dumps({"thinking": "", "response": '"diners": 4}', "done": False}).encode("utf-8") + b"\n",
        json.dumps({"thinking": "", "response": "", "done": True, "total_duration": 2500000000, "eval_count": 42}).encode("utf-8") + b"\n",
    ]

    mock_response = MagicMock()
    mock_response.__iter__.return_value = iter(stream_lines)

    client = OllamaClient(timeout=720, show_reasoning=True)
    captured_stdout = io.StringIO()

    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.return_value.__enter__.return_value = mock_response
        with contextlib.redirect_stdout(captured_stdout):
            result = client.generate(
                "Extract recipe prompt text",
                system_prompt="You are a culinary assistant.",
            )

        # Verify request payload enabled streaming and thinking, and used configured timeout
        sent_req = mock_urlopen.call_args[0][0]
        sent_payload = json.loads(sent_req.data.decode("utf-8"))
        self.assertTrue(sent_payload["stream"])
        self.assertTrue(sent_payload["think"])
        self.assertEqual(mock_urlopen.call_args[1]["timeout"], 720)

    output = captured_stdout.getvalue()
    self.assertIn("[Ollama: System Prompt]", output)
    self.assertIn("You are a culinary assistant.", output)
    self.assertIn("[Ollama: Prompt]", output)
    self.assertIn("Extract recipe prompt text", output)
    self.assertIn("[Ollama: Razonamiento]", output)
    self.assertIn("Analizando ingredientes... Calculando raciones.", output)
    self.assertIn("[Ollama: Respuesta]", output)
    self.assertIn('{"name": "Lentejas", "diners": 4}', output)
    self.assertIn("[Ollama: Fin]", output)
    self.assertIn("2.50s", output)
    self.assertEqual(result["name"], "Lentejas")
    self.assertEqual(result["diners"], 4)


def test_ollama_client_show_reasoning_think_fallback(self):
    """
    Test that OllamaClient gracefully retries without 'think' if the model rejects it with HTTP 400.
    """
    http_err = urllib.error.HTTPError(
        url="http://localhost:11434/api/generate",
        code=400,
        msg="Bad Request",
        hdrs=None,
        fp=io.BytesIO(b'{"error":"model does not support thinking"}'),
    )
    stream_lines = [
        json.dumps({"response": '{"name": "Pasta al Pesto", "diners": 2}', "done": True}).encode("utf-8") + b"\n",
    ]
    mock_response = MagicMock()
    mock_response.__iter__.return_value = iter(stream_lines)

    ctx_manager = MagicMock()
    ctx_manager.__enter__.return_value = mock_response

    client = OllamaClient(show_reasoning=True)
    captured_stdout = io.StringIO()

    with patch("urllib.request.urlopen", side_effect=[http_err, ctx_manager]) as mock_urlopen:
        with contextlib.redirect_stdout(captured_stdout):
            result = client.generate("Extract recipe")

        self.assertEqual(mock_urlopen.call_count, 2)
        first_payload = json.loads(mock_urlopen.call_args_list[0][0][0].data.decode("utf-8"))
        second_payload = json.loads(mock_urlopen.call_args_list[1][0][0].data.decode("utf-8"))
        self.assertTrue(first_payload.get("think"))
        self.assertNotIn("think", second_payload)
        self.assertTrue(second_payload.get("stream"))

    self.assertEqual(result["name"], "Pasta al Pesto")
    self.assertIn("no soporta el parámetro 'think'", captured_stdout.getvalue())


def test_ollama_client_parse_json_strips_think_tags(self):
    """
    Test that inline <think>...</think> blocks containing braces do not corrupt JSON extraction.
    """
    raw = (
        '<think>Considerando formato {"draft": true} antes de responder.</think>\n'
        '{"name": "Crema de Calabaza", "diners": 3}'
    )
    parsed = OllamaClient._parse_json_response(raw)
    self.assertEqual(parsed["name"], "Crema de Calabaza")
    self.assertEqual(parsed["diners"], 3)


def test_management_command_import_recipe_timeout_and_show_reasoning(self):
    """
    Test import_recipe management command accepts --timeout and --show-reasoning options and validates --timeout.
    """
    # Invalid timeout should raise CommandError
    with self.assertRaises(CommandError):
        call_command(
            "import_recipe",
            url="https://example.com/test",
            username="authorized_1",
            timeout=0,
        )

    stream_lines = [
        json.dumps({"thinking": "Pensando receta de arroz...", "response": "", "done": False}).encode("utf-8") + b"\n",
        json.dumps(
            {
                "response": json.dumps(
                    {
                        "name": "Arroz Caldoso CLI Test",
                        "comment": "Receta de prueba CLI",
                        "food_type": "Homemade food",
                        "categories": [],
                        "diners": 4,
                        "ingredients": [],
                        "steps": "1. Cocer el arroz.",
                    }
                ),
                "done": True,
            }
        ).encode("utf-8")
        + b"\n",
    ]
    mock_response = MagicMock()
    mock_response.__iter__.return_value = iter(stream_lines)

    captured_stdout = io.StringIO()
    cmd_out = io.StringIO()

    with patch.object(RecipeTextExtractor, "extract_from_url", return_value=("Receta de arroz", "Arroz")):
        with patch("urllib.request.urlopen") as mock_urlopen:
            mock_urlopen.return_value.__enter__.return_value = mock_response
            with contextlib.redirect_stdout(captured_stdout):
                call_command(
                    "import_recipe",
                    url="https://example.com/arroz",
                    username="authorized_1",
                    show_reasoning=True,
                    timeout=900,
                    stdout=cmd_out,
                )

            self.assertEqual(mock_urlopen.call_args[1]["timeout"], 900)
            sent_payload = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))
            self.assertTrue(sent_payload["stream"])
            self.assertTrue(sent_payload["think"])

    self.assertIn("[Ollama: System Prompt]", captured_stdout.getvalue())
    self.assertIn("[Ollama: Prompt]", captured_stdout.getvalue())
    self.assertIn("Receta de arroz", captured_stdout.getvalue())
    self.assertIn("Pensando receta de arroz...", captured_stdout.getvalue())
    self.assertIn("timeout: 900s", cmd_out.getvalue())
    self.assertIn("show_reasoning: True", cmd_out.getvalue())
    recipe = models.Recipes.objects.filter(name__icontains="Arroz Caldoso CLI Test").first()
    self.assertIsNotNone(recipe)








