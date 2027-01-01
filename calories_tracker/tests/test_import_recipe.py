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

    mock_audio_extracted_text = (
        "Título: Paella Marinera YouTube\n"
        "Comensales: 4\n"
        "Ingredientes: 400 g de arroz bomba, marisco variado.\n"
        "Pasos: 1. Sofreír marisco. 2. Añadir arroz y caldo."
    )

    with patch.object(YouTubeHelper, "extract_full_youtube_data", return_value=mock_yt_data):
        with patch.object(YouTubeHelper, "fetch_thumbnail", return_value=(b"thumbnail_bytes", "image/jpeg")):
            with patch.object(
                OllamaClient,
                "generate",
                side_effect=[mock_audio_extracted_text, mock_recipe_json],
            ) as mock_generate:
                with contextlib.redirect_stdout(io.StringIO()):
                    recipe, elaboration = importer.import_recipe(
                        url="https://www.youtube.com/watch?v=mockvideoid",
                        user=self.user_authorized_1,
                    )

                # Verify two-stage pipeline:
                # Stage 1: standalone audio extraction (plain text, audio_base64 attached, think=False, no catalogs)
                # Stage 2: text-only catalog ID mapping & strict JSON (audio_base64=None, includes Stage 1 text)
                self.assertEqual(mock_generate.call_count, 2)
                stage1_kwargs = mock_generate.call_args_list[0][1]
                stage2_kwargs = mock_generate.call_args_list[1][1]

                self.assertEqual(stage1_kwargs.get("audio_base64"), "bW9ja19hdWRpb19kYXRh")
                self.assertFalse(stage1_kwargs.get("format_json"))
                self.assertFalse(stage1_kwargs.get("think"))
                self.assertNotIn("AVAILABLE CATALOGS", stage1_kwargs.get("prompt", ""))

                self.assertIsNone(stage2_kwargs.get("audio_base64"))
                self.assertTrue(stage2_kwargs.get("format_json"))
                self.assertIn("AVAILABLE CATALOGS", stage2_kwargs.get("prompt", ""))
                self.assertIn("400 g de arroz bomba", stage2_kwargs.get("prompt", ""))

    # Verify both phase timings were recorded
    self.assertIsNotNone(importer.phase_timings["phase1_audio_seconds"])
    self.assertIsNotNone(importer.phase_timings["phase2_catalog_json_seconds"])
    self.assertGreaterEqual(importer.phase_timings["total_llm_seconds"], 0.0)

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
    # Default timeout should be increased to 600s and num_predict to 16384
    default_client = OllamaClient()
    self.assertEqual(default_client.timeout, 600)
    self.assertEqual(default_client.num_predict, 16384)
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

    # Verify request payload enabled streaming, thinking, anti-repetition options, and configured timeout
    sent_req = mock_urlopen.call_args[0][0]
    sent_payload = json.loads(sent_req.data.decode("utf-8"))
    self.assertTrue(sent_payload["stream"])
    self.assertTrue(sent_payload["think"])
    self.assertEqual(sent_payload["options"]["repeat_penalty"], 1.15)
    self.assertEqual(sent_payload["options"]["num_ctx"], 8192)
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
    self.assertIn("LLM Phase Timings:", cmd_out.getvalue())
    self.assertIn("Phase 2 (Recipe & typologies JSON):", cmd_out.getvalue())
    self.assertIn("Phase 3 (Contextual product selection):", cmd_out.getvalue())
    self.assertIn("Total LLM time:", cmd_out.getvalue())
    recipe = models.Recipes.objects.filter(name__icontains="Arroz Caldoso CLI Test").first()
    self.assertIsNotNone(recipe)


def test_parse_recipe_prompt_includes_all_translated_typologies_and_byte_size(self):
    """
    Test that parse_recipe_with_llm injects all localized FoodTypes, RecipesCategories,
    MeasuresTypes, and target-user active Products as id:name catalogs and logs exact UTF-8 prompt byte size.
    """
    company = models.Companies.objects.create(
        name="HacendadoTest",
        obsolete=False,
        user=self.user_authorized_1,
    )
    active_prod = models.Products.objects.create(
        name="Pechuga de pollo catalogo",
        amount=Decimal("100.000"),
        calories=Decimal("110.000"),
        food_types=models.FoodTypes.objects.first(),
        companies=company,
        glutenfree=True,
        obsolete=False,
        user=self.user_authorized_1,
    )
    obsolete_prod = models.Products.objects.create(
        name="Producto obsoleto catalogo",
        amount=Decimal("100.000"),
        calories=Decimal("100.000"),
        food_types=models.FoodTypes.objects.first(),
        glutenfree=True,
        obsolete=True,
        user=self.user_authorized_1,
    )
    other_user_prod = models.Products.objects.create(
        name="Producto otro usuario catalogo",
        amount=Decimal("100.000"),
        calories=Decimal("100.000"),
        food_types=models.FoodTypes.objects.first(),
        glutenfree=True,
        obsolete=False,
        user=self.user_authorized_2,
    )

    importer = RecipeImporter(locale="es")
    captured_stdout = io.StringIO()

    with patch.object(OllamaClient, "generate", return_value={"name": "Test", "ingredients": []}) as mock_generate:
        with contextlib.redirect_stdout(captured_stdout):
            importer.parse_recipe_with_llm(
                content_text="Receta de prueba con pechuga de pollo",
                user=self.user_authorized_1,
                locale="es",
            )

        call_kwargs = mock_generate.call_args[1]
        sent_prompt = call_kwargs["prompt"]
        sent_system = call_kwargs["system_prompt"]

    # Verify localized FoodTypes, RecipesCategories, MeasuresTypes with IDs in Stage 2 prompt
    meat_ft = models.FoodTypes.objects.get(name="Meat")
    chicken_cat = models.RecipesCategories.objects.get(name="Chicken")
    grams_mt = models.MeasuresTypes.objects.get(name="Grams")

    self.assertIn(f"{meat_ft.id}:Carne", sent_prompt)
    self.assertIn(f"{chicken_cat.id}:Pollo", sent_prompt)
    self.assertIn(f"{grams_mt.id}:Gramos", sent_prompt)

    # Stage 2 keeps prompt compact (no full product dump; products are matched & disambiguated in Stage 3)
    self.assertNotIn("Producto obsoleto catalogo", sent_prompt)
    self.assertNotIn("Producto otro usuario catalogo", sent_prompt)

    # Verify schema asks for typology IDs and canonical product_name directly
    self.assertIn('"food_type_id"', sent_prompt)
    self.assertIn('"category_ids"', sent_prompt)
    self.assertIn('"product_name"', sent_prompt)
    self.assertIn('"measure_type_id"', sent_prompt)
    self.assertIn("single pass", sent_prompt)

    # Verify exact UTF-8 byte size is logged to console
    expected_sys_bytes = len(sent_system.encode("utf-8"))
    expected_prompt_bytes = len(sent_prompt.encode("utf-8"))
    expected_total_bytes = expected_sys_bytes + expected_prompt_bytes
    output = captured_stdout.getvalue()
    self.assertIn(f"Tamaño del prompt: {expected_total_bytes} bytes", output)
    self.assertIn(f"system: {expected_sys_bytes} bytes", output)
    self.assertIn(f"prompt: {expected_prompt_bytes} bytes", output)


def test_save_recipe_and_elaboration_using_direct_ids(self):
    """
    Test direct ID-based resolution for food_type_id, category_ids, product_id, and measure_type_id
    while preserving strict user isolation on product_id.
    """
    importer = RecipeImporter(locale="es")

    fish_ft = models.FoodTypes.objects.get(name="Fish")
    fish_cat = models.RecipesCategories.objects.get(name="Fish")
    rice_cat = models.RecipesCategories.objects.get(name="Rice")
    ml_measure = models.MeasuresTypes.objects.get(name="Milliliter")
    g_measure = models.MeasuresTypes.objects.get(name="Grams")

    user1_prod = models.Products.objects.create(
        name="Merluza directa ID",
        amount=Decimal("100.000"),
        calories=Decimal("90.000"),
        food_types=fish_ft,
        glutenfree=True,
        obsolete=False,
        user=self.user_authorized_1,
    )
    user2_prod = models.Products.objects.create(
        name="Aceite otro usuario ID",
        amount=Decimal("100.000"),
        calories=Decimal("880.000"),
        food_types=models.FoodTypes.objects.first(),
        glutenfree=True,
        obsolete=False,
        user=self.user_authorized_2,
    )

    recipe_data = {
        "name": "Arroz con Merluza ID Test",
        "comment": "Receta creada directamente con IDs",
        "food_type_id": fish_ft.id,
        "category_ids": [fish_cat.id, rice_cat.id, 999999],
        "diners": 3,
        "ingredients": [
            {
                "product_id": user1_prod.id,
                "name": "300 g de merluza fresca",
                "amount": 300,
                "measure_type_id": g_measure.id,
                "comment": "en lomos",
            },
            {
                "product_id": user2_prod.id,
                "name": "50 ml de aceite otro usuario",
                "amount": 50,
                "measure_type_id": ml_measure.id,
                "comment": "",
            },
            {
                "product_id": None,
                "name": "1 pizca de azafrán",
                "amount": 1,
                "measure_type_id": g_measure.id,
                "comment": "opcional",
            },
        ],
        "steps": "1. Cocinar Merluza directa ID con arroz.",
    }

    captured_stdout = io.StringIO()
    with contextlib.redirect_stdout(captured_stdout):
        recipe = importer.save_recipe(
            recipe_data=recipe_data,
            user=self.user_authorized_1,
            source_url="https://example.com/merluza-id",
            locale="es",
        )
        elaboration = importer.create_automatic_elaboration(
            recipe=recipe,
            recipe_data=recipe_data,
            user=self.user_authorized_1,
            locale="es",
        )

    # Verify direct FoodType and Categories IDs
    self.assertEqual(recipe.food_types_id, fish_ft.id)
    self.assertEqual(
        set(recipe.recipes_categories.values_list("id", flat=True)),
        {fish_cat.id, rice_cat.id},
    )

    # Verify direct product_id & measure_type_id resolution with strict user isolation
    through_items = models.ElaborationsProductsInThrough.objects.filter(elaborations=elaboration)
    self.assertEqual(through_items.count(), 1)
    pi = through_items.first()
    self.assertEqual(pi.products_id, user1_prod.id)
    self.assertEqual(pi.measures_types_id, g_measure.id)
    self.assertEqual(pi.amount, Decimal("300.000"))

    # Verify mention span was inserted and direct ID log printed
    self.assertIn("mention_ingredients", elaboration.elaborations_texts.text)
    self.assertIn(f"Ingrediente vinculado por ID ({user1_prod.id})", captured_stdout.getvalue())


def test_ollama_client_length_limit_during_thinking_error(self):
    """
    Test that exhausting num_predict during reasoning raises a clear RuntimeError mentioning num_predict.
    """
    stream_lines = [
        json.dumps({"thinking": "Pensando demasiado...", "response": "", "done": False}).encode("utf-8") + b"\n",
        json.dumps(
            {
                "thinking": "",
                "response": "",
                "done": True,
                "done_reason": "length",
                "total_duration": 5000000000,
                "eval_count": 16384,
            }
        ).encode("utf-8")
        + b"\n",
    ]
    mock_response = MagicMock()
    mock_response.__iter__.return_value = iter(stream_lines)

    client = OllamaClient(show_reasoning=True)
    captured_stdout = io.StringIO()

    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.return_value.__enter__.return_value = mock_response
        with contextlib.redirect_stdout(captured_stdout):
            with self.assertRaises(RuntimeError) as ctx:
                client.generate("Extract recipe")

    self.assertIn("num_predict", str(ctx.exception))
    self.assertIn("motivo: length", captured_stdout.getvalue())


def test_multi_candidate_contextual_product_selection(self):
    """
    Test Stage 3 multi-candidate collection (ProductMatcher.find_similar_products never stops at
    first match) and contextual LLM product_id selection using recipe context.
    """
    company_hac = models.Companies.objects.create(
        name="HacendadoCtx",
        obsolete=False,
        user=self.user_authorized_1,
    )
    company_pas = models.Companies.objects.create(
        name="PascualCtx",
        obsolete=False,
        user=self.user_authorized_1,
    )
    ft_fats = models.FoodTypes.objects.first()

    butter_generic = models.Products.objects.create(
        name="Mantequilla",
        amount=Decimal("100.000"),
        calories=Decimal("717.000"),
        food_types=ft_fats,
        glutenfree=True,
        obsolete=False,
        user=self.user_authorized_1,
    )
    butter_unsalted = models.Products.objects.create(
        name="Mantequilla sin sal añadida",
        amount=Decimal("100.000"),
        calories=Decimal("717.000"),
        food_types=ft_fats,
        companies=company_hac,
        glutenfree=True,
        obsolete=False,
        user=self.user_authorized_1,
    )
    butter_pascual = models.Products.objects.create(
        name="Mantequilla",
        amount=Decimal("100.000"),
        calories=Decimal("717.000"),
        food_types=ft_fats,
        companies=company_pas,
        glutenfree=True,
        obsolete=False,
        user=self.user_authorized_1,
    )
    butter_other_user = models.Products.objects.create(
        name="Mantequilla otro usuario",
        amount=Decimal("100.000"),
        calories=Decimal("717.000"),
        food_types=ft_fats,
        glutenfree=True,
        obsolete=False,
        user=self.user_authorized_2,
    )

    # 1. Verify find_similar_products collects ALL 3 similar products (does not stop at first 1.0 match)
    user1_prods = [butter_generic, butter_unsalted, butter_pascual]
    similar = ProductMatcher.find_similar_products(["Mantequilla", "60 g de mantequilla derretida"], user1_prods)
    found_ids = [p.pk for p, _score in similar]
    self.assertEqual(set(found_ids), {butter_generic.pk, butter_unsalted.pk, butter_pascual.pk})

    # 2. Verify select_products_by_context sends all 3 candidates + recipe context and applies chosen ID
    importer = RecipeImporter(locale="es")
    recipe_data = {
        "name": "Bizcocho de Mantequilla sin Sal",
        "comment": "Repostería dulce con mantequilla sin sal derretida",
        "steps": "1. Derretir 60 g de mantequilla sin sal y mezclar.",
        "ingredients": [
            {
                "name": "60 g de mantequilla sin sal derretida",
                "product_name": "Mantequilla",
                "amount": 60,
                "measure_type_id": 1,
                "comment": "derretida",
            },
            {
                "name": "1 pizca de ingrediente inexistente xyz",
                "product_name": "Ingrediente inexistente xyz",
                "amount": 1,
                "measure_type_id": 1,
                "comment": "",
            },
        ],
    }

    mock_selection_response = {
        "selections": [
            {
                "index": 0,
                "product_id": butter_unsalted.pk,
                "reason": "La receta de bizcocho especifica mantequilla sin sal.",
            },
        ]
    }
    captured_stdout = io.StringIO()
    with patch.object(OllamaClient, "generate", return_value=mock_selection_response) as mock_generate:
        with contextlib.redirect_stdout(captured_stdout):
            updated = importer.select_products_by_context(
                recipe_data=recipe_data,
                user=self.user_authorized_1,
                locale="es",
            )

        mock_generate.assert_called_once()
        stage3_prompt = mock_generate.call_args[1]["prompt"]
        self.assertIn(f"{butter_generic.pk}:Mantequilla", stage3_prompt)
        self.assertIn(f"{butter_unsalted.pk}:Mantequilla sin sal añadida (HacendadoCtx)", stage3_prompt)
        self.assertIn(f"{butter_pascual.pk}:Mantequilla (PascualCtx)", stage3_prompt)
        self.assertNotIn(str(butter_other_user.pk), stage3_prompt)
        self.assertIn("Bizcocho de Mantequilla sin Sal", stage3_prompt)
        self.assertIn("60 Gramos", stage3_prompt)

    self.assertEqual(updated["ingredients"][0]["product_id"], butter_unsalted.pk)
    self.assertIsNone(updated["ingredients"][1]["product_id"])
    self.assertIsNotNone(importer.phase_timings["phase3_product_selection_seconds"])
    self.assertIn("Motivo: La receta de bizcocho especifica mantequilla sin sal.", captured_stdout.getvalue())











