from base64 import b64decode


def _decode_base64_file(raw_content: str, raw_mime: str | None = None) -> tuple[bytes, str | None]:
    """
    Decode a Base64-encoded file payload, supporting both raw Base64 strings and
    `data:<mime>;base64,<payload>` data URLs.

    :param raw_content: Base64 string or data URL.
    :param raw_mime: Optional explicit MIME type sent alongside the content.
    :return: Tuple of `(decoded_bytes, resolved_mime)`.
    """
    content_str = raw_content.strip()
    detected_mime = raw_mime
    if content_str.startswith("data:") and ";base64," in content_str:
        header, content_str = content_str.split(";base64,", 1)
        if not detected_mime:
            detected_mime = header[len("data:"):].strip() or None
    return b64decode(content_str.encode("utf-8")), detected_mime


def _save_or_update_file(
    existing_file: models.Files | None,
    raw_content: str | None,
    raw_mime: str | None,
    user,
) -> models.Files | None:
    """
    Create or update a `Files` record from a Base64 content string.

    Clears any cached `thumbnail` when replacing an existing file's content so the
    thumbnail is regenerated from the updated image. Returns `existing_file` unchanged
    if `raw_content` is `None` or empty.

    :param existing_file: Existing `models.Files` instance or `None`.
    :param raw_content: Base64 string (or data URL) with the new file content.
    :param raw_mime: Optional MIME type for the new file.
    :param user: Owner `User` instance.
    :return: Created/updated `models.Files` instance, or `existing_file` if no content provided.
    """
    if raw_content is None or not str(raw_content).strip():
        return existing_file

    decoded_bytes, resolved_mime = _decode_base64_file(str(raw_content), raw_mime)
    file_obj = existing_file if existing_file is not None else models.Files()
    # Clear cached thumbnail so it is regenerated from the new content
    file_obj.thumbnail = None
    file_obj.content = decoded_bytes
    file_obj.size = len(decoded_bytes)
    file_obj.mime = resolved_mime or file_obj.mime or "application/octet-stream"
    file_obj.user = user
    file_obj.save()
    return file_obj
from rest_framework import serializers
#from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema_field
from drf_spectacular.types import OpenApiTypes
from calories_tracker import models
from request_casting.request_casting import object_from_url, id_from_url


class ActivitiesSerializer(serializers.HyperlinkedModelSerializer):
    localname = serializers.SerializerMethodField()
    class Meta:
        model = models.Activities
        fields = ('url', 'id', 'name', 'description', 'multiplier', 'localname')

    @extend_schema_field(OpenApiTypes.STR)
    def get_localname(self, obj):
        return  _(obj.name)

class AdditiveRisksSerializer(serializers.HyperlinkedModelSerializer):
    localname = serializers.SerializerMethodField()
    class Meta:
        model = models.AdditiveRisks
        fields = ('url', 'id', 'name', 'localname')

    @extend_schema_field(OpenApiTypes.STR)
    def get_localname(self, obj):
        return  _(obj.name)

class AdditivesSerializer(serializers.HyperlinkedModelSerializer):
    fullname = serializers.SerializerMethodField()
    class Meta:
        model = models.Additives
        fields = ('url', 'id', 'name', 'description', 'additive_risks', 'fullname')
        
    @extend_schema_field(OpenApiTypes.STR)
    def get_fullname(self, o):
        return o.fullname()
        
        
class BiometricsSerializer(serializers.HyperlinkedModelSerializer):
    bmr = serializers.SerializerMethodField()
    imc = serializers.SerializerMethodField()
    imc_comment = serializers.SerializerMethodField()
    recommended_carbohydrate = serializers.SerializerMethodField()
    recommended_fat = serializers.SerializerMethodField()
    recommended_fiber = serializers.SerializerMethodField()
    recommended_protein = serializers.SerializerMethodField()
    recommended_sugars = serializers.SerializerMethodField()
    recommended_sodium = serializers.SerializerMethodField()
    class Meta:
        model = models.Biometrics
        fields = ('url', 'id', 'datetime', 'height', 'weight', 'weight_wishes', 'activities', 'bmr', 'imc', 'imc_comment', 'recommended_carbohydrate', 'recommended_fat', 'recommended_fiber', 'recommended_protein', 'recommended_sugars', 'recommended_sodium')
                
    def create(self, validated_data):
        validated_data['user']=self.context.get("request").user
        created=serializers.HyperlinkedModelSerializer.create(self,  validated_data)
        return created
        
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_bmr(self, o):
        return o.bmr()
        
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_imc(self, o):
        return o.imc()
    @extend_schema_field(OpenApiTypes.STR)
    def get_imc_comment(self, o):
        return o.imc_comment()
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_recommended_carbohydrate(self, o):
        return o.recommended_carbohydrate()
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_recommended_fat(self, o):
        return o.recommended_fat()
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_recommended_fiber(self, o):
        return o.recommended_fiber()
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_recommended_protein(self, o):
        return o.recommended_protein()
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_recommended_sugars(self, o):
        return o.recommended_sugars()
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_recommended_sodium(self, o):
        return o.recommended_sodium()

class CompaniesSerializer(serializers.HyperlinkedModelSerializer):
    is_deletable = serializers.SerializerMethodField()
    uses=serializers.IntegerField(read_only=True)

    class Meta:
        model = models.Companies
        fields = ('url', 'id', 'name', 'last', 'obsolete', 'uses', 'is_deletable')
        
    def create(self, validated_data):
        validated_data['user']=self.context.get("request").user
        validated_data['last']=timezone.now()
        created=serializers.HyperlinkedModelSerializer.create(self,  validated_data)
        created.uses=0#Needed to create although is read-only
        return created

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_deletable(self, o):
        if o.uses>0:
            return False
        return True

class ElaboratedProductsProductsInThroughSerializer(serializers.HyperlinkedModelSerializer):
    class Meta:
        model = models.ElaboratedProductsProductsInThrough

        fields = ('id','url','products',  'amount', 'elaborated_products' )
        
class ElaboratedProductsSerializer(serializers.HyperlinkedModelSerializer):
    products_in = ElaboratedProductsProductsInThroughSerializer(many=True, read_only=True, source="elaboratedproductsproductsinthrough_set")
    calories = serializers.SerializerMethodField()
    fat = serializers.SerializerMethodField()
    protein = serializers.SerializerMethodField()
    carbohydrate = serializers.SerializerMethodField()
    salt = serializers.SerializerMethodField()
    cholesterol = serializers.SerializerMethodField()
    sodium = serializers.SerializerMethodField()
    potassium = serializers.SerializerMethodField()
    fiber = serializers.SerializerMethodField()
    sugars = serializers.SerializerMethodField()
    saturated_fat = serializers.SerializerMethodField()
    ferrum = serializers.SerializerMethodField()
    magnesium = serializers.SerializerMethodField()
    phosphor = serializers.SerializerMethodField()
    calcium = serializers.SerializerMethodField()
    glutenfree = serializers.SerializerMethodField()
    additives_risk = serializers.SerializerMethodField()
    fullname = serializers.SerializerMethodField()

    class Meta:
        model = models.ElaboratedProducts
        fields = ('url', 'id', 'name', 'last', 'obsolete', 'food_types', 'final_amount', 'products_in', 'calories', 
        'fat', 'protein', 'carbohydrate', 'salt', 'cholesterol', 'sodium', 'potassium', 'fiber', 'sugars', 
        'saturated_fat', 'ferrum', 'magnesium', 'phosphor', 'calcium', 'glutenfree', 'additives_risk', "fullname",  "comment", "recipes")

    def create(self, validated_data):
        data=self.context.get("request").data
        validated_data['user']=self.context.get("request").user
        validated_data['last']=timezone.now()
        created=serializers.HyperlinkedModelSerializer.create(self,  validated_data)
        created.save()
        if "products_in" in data:
            for d in data["products_in"]:
                #Create all new
                th=models.ElaboratedProductsProductsInThrough()
                th.amount=d["amount"]
                th.products=object_from_url(d["products"], models.Products)
                th.elaborated_products=created
                th.save()
        created.save()
        created.update_associated_product()
        return created
        
         
    def update(self, instance, validated_data):
        """
        Update an ElaboratedProducts instance and synchronize its associated product.

        When `products_in` is omitted (e.g. partial PATCH updating only `recipes` or metadata),
        existing `ElaboratedProductsProductsInThrough` rows are preserved untouched.
        When `products_in` is provided, matching rows are updated in place (preserving their IDs),
        new rows are created, and only removed rows are deleted.
        """
        data=self.context.get("request").data
        validated_data['user']=instance.user
        validated_data['last']=timezone.now()
        
        updated=serializers.HyperlinkedModelSerializer.update(self, instance, validated_data)
        updated.save()

        # Only synchronize products_in when explicitly included in the request payload
        if "products_in" in data:
            existing_rows = list(
                models.ElaboratedProductsProductsInThrough.objects.filter(elaborated_products=updated)
            )
            existing_by_id = {row.pk: row for row in existing_rows}
            kept_ids = set()

            for d in data["products_in"]:
                product = object_from_url(d["products"], models.Products)
                th = None

                # 1. Match existing row by explicit id if provided
                raw_id = d.get("id")
                if raw_id is not None and raw_id in existing_by_id and raw_id not in kept_ids:
                    th = existing_by_id[raw_id]
                else:
                    # 2. Otherwise match an unused existing row for the same product
                    for row in existing_rows:
                        if row.pk not in kept_ids and row.products_id == product.pk:
                            th = row
                            break

                if th is None:
                    th = models.ElaboratedProductsProductsInThrough(elaborated_products=updated)

                th.products = product
                th.amount = d["amount"]
                th.save()
                kept_ids.add(th.pk)

            # Delete only rows that were removed from products_in
            removed_ids = [row.pk for row in existing_rows if row.pk not in kept_ids]
            if removed_ids:
                models.ElaboratedProductsProductsInThrough.objects.filter(pk__in=removed_ids).delete()

        # Clear cached products_in if present so associated product recalculates from updated rows
        if hasattr(updated, "_products_in"):
            delattr(updated, "_products_in")

        updated.save()
        updated.update_associated_product()
        return updated
        
        

    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_calories(self, o):
        return o.getElaboratedProductComponent("calories")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_fat(self, o):
        return o.getElaboratedProductComponent("fat")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_protein(self, o):
        return o.getElaboratedProductComponent("protein")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_carbohydrate(self, o):
        return o.getElaboratedProductComponent("carbohydrate")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_salt(self, o):
        return o.getElaboratedProductComponent("salt")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_cholesterol(self, o):
        return o.getElaboratedProductComponent("cholesterol")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_sodium(self, o):
        return o.getElaboratedProductComponent("sodium")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_potassium(self, o):
        return o.getElaboratedProductComponent("potassium")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_fiber(self, o):
        return o.getElaboratedProductComponent("fiber")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_sugars(self, o):
        return o.getElaboratedProductComponent("sugars")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_saturated_fat(self, o):
        return o.getElaboratedProductComponent("saturated_fat")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_ferrum(self, o):
        return o.getElaboratedProductComponent("ferrum")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_magnesium(self, o):
        return o.getElaboratedProductComponent("magnesium")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_phosphor(self, o):
        return o.getElaboratedProductComponent("phosphor")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_calcium(self, o):
        return o.getElaboratedProductComponent("calcium")
    @extend_schema_field(OpenApiTypes.BOOL)
    def get_glutenfree(self, o):
        return o.is_glutenfree()
        
    @extend_schema_field(OpenApiTypes.INT)
    def get_additives_risk(self, o):
        return o.additives_risk()

    ## For common development with products 
    @extend_schema_field(OpenApiTypes.STR)
    def get_fullname(self, o):
        return o.name


class FoodTypesSerializer(serializers.HyperlinkedModelSerializer):
    localname = serializers.SerializerMethodField()
    class Meta:
        model = models.FoodTypes
        fields = ('url', 'id', 'name', 'localname')
    @extend_schema_field(OpenApiTypes.STR)
    def get_localname(self, obj):
        return  _(obj.name)

class FilesSerializer(serializers.HyperlinkedModelSerializer):
    url_thumbnail = serializers.SerializerMethodField()
    url_content = serializers.SerializerMethodField()
    humansize=serializers.SerializerMethodField()
    extension=serializers.SerializerMethodField()
    class Meta:
        model = models.Files
        fields = ('url', 'id', 'mime', 'size', 'humansize', 'url_content', 'url_thumbnail', 'extension')
        
    def get_url_thumbnail(self, o):
        return o.url_thumbnail(self.context.get("request"))
    def get_url_content(self, o):
        return o.url_content(self.context.get("request"))
    def get_humansize(self, o):
        return o.humansize()
    def get_extension(self, o):
        return o.extension()
        

class FormatsSerializer(serializers.HyperlinkedModelSerializer):
    localname = serializers.SerializerMethodField()
    class Meta:
        model = models.Formats
        fields = ('url', 'id', 'name', 'localname')

    @extend_schema_field(OpenApiTypes.STR)
    def get_localname(self, obj):
        return  _(obj.name)

class MealsSerializer(serializers.HyperlinkedModelSerializer):
    calories = serializers.SerializerMethodField()
    fat = serializers.SerializerMethodField()
    protein = serializers.SerializerMethodField()
    carbohydrate = serializers.SerializerMethodField()
    salt = serializers.SerializerMethodField()
    cholesterol = serializers.SerializerMethodField()
    sodium = serializers.SerializerMethodField()
    potassium = serializers.SerializerMethodField()
    fiber = serializers.SerializerMethodField()
    sugars = serializers.SerializerMethodField()
    saturated_fat = serializers.SerializerMethodField()
    ferrum = serializers.SerializerMethodField()
    magnesium = serializers.SerializerMethodField()
    phosphor = serializers.SerializerMethodField()
    calcium = serializers.SerializerMethodField()
    glutenfree = serializers.SerializerMethodField()
    class Meta:
        model = models.Meals
        fields = ('url', 'id', 'datetime', 'products', 'amount', 'calories', 
        'fat', 'protein', 'carbohydrate', 'salt', 'cholesterol', 'sodium', 'potassium', 'fiber', 'sugars', 
        'saturated_fat', 'ferrum', 'magnesium', 'phosphor', 'calcium', 'glutenfree')       

    def create(self, validated_data):
        validated_data['user']=self.context.get("request").user
        created=serializers.HyperlinkedModelSerializer.create(self,  validated_data)
        return created
        
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_calories(self, o):
        return o.getProductComponent("calories", 0)
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_fat(self, o):
        return o.getProductComponent("fat")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_protein(self, o):
        return o.getProductComponent("protein")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_carbohydrate(self, o):
        return o.getProductComponent("carbohydrate")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_salt(self, o):
        return o.getProductComponent("salt")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_cholesterol(self, o):
        return o.getProductComponent("cholesterol")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_sodium(self, o):
        return o.getProductComponent("sodium")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_potassium(self, o):
        return o.getProductComponent("potassium")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_fiber(self, o):
        return o.getProductComponent("fiber")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_sugars(self, o):
        return o.getProductComponent("sugars")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_saturated_fat(self, o):
        return o.getProductComponent("saturated_fat")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_ferrum(self, o):
        return o.getProductComponent("ferrum")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_magnesium(self, o):
        return o.getProductComponent("magnesium")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_phosphor(self, o):
        return o.getProductComponent("phosphor")
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_calcium(self, o):
        return o.getProductComponent("calcium")
    @extend_schema_field(OpenApiTypes.BOOL)
    def get_glutenfree(self, o):
        return o.products.glutenfree
    





class PillEventsSerializer(serializers.HyperlinkedModelSerializer):
    is_taken= serializers.SerializerMethodField()
    class Meta:
        model = models.PillEvents
        fields = ('url', 'id', 'pillname', 'dt', 'dt_intake', 'highlight_late', 'is_taken')
    
    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_taken(self, obj):
        return  obj.is_taken()

    def create(self, validated_data):
        request = self.context.get("request")
        validated_data['user']=request.user
        created=serializers.HyperlinkedModelSerializer.create(self,  validated_data)
        return created
        
         
    def update(self, instance, validated_data):
        validated_data['user']=instance.user
        updated=serializers.HyperlinkedModelSerializer.update(self, instance, validated_data)
        return updated


class PotsSerializer(serializers.HyperlinkedModelSerializer):
    fullname = serializers.SerializerMethodField()
    volume = serializers.SerializerMethodField()
    photo=FilesSerializer(read_only=True)
    class Meta:
        model = models.Pots
        fields = ('url', 'id', 'name', 'fullname', 'diameter', 'weight', 'height', 'volume', 'photo')

    @extend_schema_field(OpenApiTypes.STR)
    def get_fullname(self, obj):
        return  _(obj.fullname())

    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_volume(self, obj):
        return  obj.volume()

    def create(self, validated_data):
        """
        Create a `Pots` instance and optionally attach an uploaded Base64 photo.
        """
        request=self.context.get("request")
        validated_data['user']=request.user
        created=serializers.HyperlinkedModelSerializer.create(self,  validated_data)
        raw_content = request.data.get("photo_content") if "photo_content" in request.data else request.data.get("content")
        raw_mime = request.data.get("photo_mime") if "photo_mime" in request.data else request.data.get("mime")
        created.photo = _save_or_update_file(None, raw_content, raw_mime, request.user)
        created.save()
        return created

    def update(self, instance, validated_data):
        """
        Update a `Pots` instance and create or replace its associated photo when
        `photo_content` (or `content`) is provided in the request payload.
        """
        request=self.context.get("request")
        validated_data['user']=request.user
        updated=serializers.HyperlinkedModelSerializer.update(self, instance, validated_data)
        raw_content = request.data.get("photo_content") if "photo_content" in request.data else request.data.get("content")
        raw_mime = request.data.get("photo_mime") if "photo_mime" in request.data else request.data.get("mime")
        updated.photo = _save_or_update_file(instance.photo, raw_content, raw_mime, request.user)
        updated.save()
        return updated

class ProductsFormatsThroughSerializer(serializers.HyperlinkedModelSerializer):
    class Meta:
        model = models.ProductsFormatsThrough

        fields = ('amount', 'formats')
        
class ProductsSerializer(serializers.HyperlinkedModelSerializer):
    formats= ProductsFormatsThroughSerializer(many=True, read_only=True, source="productsformatsthrough_set")
    uses = serializers.IntegerField(read_only=True)
    fullname = serializers.SerializerMethodField()
    additives_risk = serializers.SerializerMethodField()
    

    is_deletable = serializers.SerializerMethodField()
    is_editable = serializers.SerializerMethodField()

    class Meta:
        model = models.Products
        fields = ('url', 'id', 'additives', 'amount', 'calcium', 'calories','carbohydrate', 'cholesterol', 'companies', 'elaborated_products', 
            'fat', 'ferrum', 'fiber', 'food_types', 'formats', 'glutenfree', 'magnesium', 'name', 'obsolete', 'phosphor', 'potassium', 
            'protein', 'salt', 'saturated_fat', 'sodium', 'sugars', 'version', 'version_description', 'version_parent', 'openfoodfacts_id', 
            'fullname', 'uses', 'is_editable', 'is_deletable', 'additives_risk','density'
        )
        
    def create(self, validated_data):
        data=self.context.get("request").data
        validated_data['user']=self.context.get("request").user
        validated_data['version']=timezone.now()
        created=serializers.HyperlinkedModelSerializer.create(self,  validated_data)
        created.save()
        if "formats" in data:
            for d in data["formats"]:
                #Create all new
                th=models.ProductsFormatsThrough()
                th.amount=d["amount"]
                th.formats=object_from_url(d["formats"], models.Formats)
                th.products=created
                th.save()
        created.save()
        
        created.uses=0#Needed to create although is read-only
        return created
        
         
    def update(self, instance, validated_data):
        data=self.context.get("request").data
        validated_data['user']=self.context.get("request").user
        validated_data['version']=timezone.now()
        
        updated=serializers.HyperlinkedModelSerializer.update(self, instance, validated_data)
        updated.save()
        
        #Delete all
        qs=models.ProductsFormatsThrough.objects.filter(products=updated)
        if len(qs)>0:
            qs.delete()

        #Create all new
        if "formats" in data:
            for d in data["formats"]:
                th=models.ProductsFormatsThrough()
                th.amount=d["amount"]
                th.formats=object_from_url(d["formats"], models.Formats)
                th.products=updated
                th.save()
        updated.save()
        
        return updated
        
    @extend_schema_field(OpenApiTypes.STR)
    def get_fullname(self, o):
        return o.fullname()
        
    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_deletable(self, o):
        """
            Uses is an annotation in view set, so if I want to serialize an item I need to calculate them object by object
        """
        if hasattr(o, "uses"):
            uses=o.uses
        else:
            uses=o.getUses()
        if uses>0:
            return False
        return True

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_is_editable(self, o):
        if o.elaborated_products is not None:
            return False
        return True
        
    @extend_schema_field(OpenApiTypes.INT)
    def get_additives_risk(self, o):
        return o.additives_risk()


class WeightWishesSerializer(serializers.HyperlinkedModelSerializer):
    localname = serializers.SerializerMethodField()
    class Meta:
        model = models.WeightWishes
        fields = ('url', 'id', 'name', 'localname')

    @extend_schema_field(OpenApiTypes.STR)
    def get_localname(self, obj):
        return  _(obj.name)
        
class RecipesCategoriesSerializer(serializers.HyperlinkedModelSerializer):
    localname = serializers.SerializerMethodField()
    class Meta:
        model = models.RecipesCategories
        fields = ('url', 'id', 'name', 'localname')

    @extend_schema_field(OpenApiTypes.STR)
    def get_localname(self, obj):
        return  _(obj.name)

class RecipesLinksSerializer(serializers.HyperlinkedModelSerializer):
    files=FilesSerializer(read_only=True)

    class Meta:
        model = models.RecipesLinks
        fields = ('url', 'id', 'datetime', 'description', 'type', 'link', 'recipes', 'files')
        
    def create(self, validated_data):
        """
        Create a `RecipesLinks` instance and optionally attach an uploaded Base64 file/image.
        """
        request = self.context.get("request")
        created=serializers.HyperlinkedModelSerializer.create(self,  validated_data)
        raw_content = request.data.get("content") if "content" in request.data else request.data.get("photo_content")
        raw_mime = request.data.get("mime") if "mime" in request.data else request.data.get("photo_mime")
        created.files = _save_or_update_file(None, raw_content, raw_mime, request.user)
        created.save()
        created.recipes.last=timezone.now()
        created.recipes.save()
        return created
    
    def update(self, instance, validated_data):
        """
        Update a `RecipesLinks` instance, replacing or creating its associated `Files`
        image/blob when `content` (or `photo_content`) is provided, while preserving the
        existing file on metadata-only updates.
        """
        request = self.context.get("request")
        updated=serializers.HyperlinkedModelSerializer.update(self, instance, validated_data)
        raw_content = request.data.get("content") if "content" in request.data else request.data.get("photo_content")
        raw_mime = request.data.get("mime") if "mime" in request.data else request.data.get("photo_mime")
        updated.files = _save_or_update_file(instance.files, raw_content, raw_mime, request.user)
        updated.save()
        updated.recipes.last=timezone.now()
        updated.recipes.save()
        return updated

class ElaborationsProductsInThroughSerializer(serializers.HyperlinkedModelSerializer):
    final_grams = serializers.SerializerMethodField()
    fullname = serializers.SerializerMethodField()
    class Meta:
        model = models.ElaborationsProductsInThrough
        fields = ('url', 'id','products', 'measures_types', 'amount', 'elaborations' , 'final_grams', 'fullname', 'comment', 'ni', 'automatic_percentage')
        
    @extend_schema_field(OpenApiTypes.FLOAT)
    def get_final_grams(self, obj):
        """
        Return the ingredient final weight in grams as a float.

        :param obj: ElaborationsProductsInThrough instance.
        :return: Float weight in grams.
        """
        return float(obj.final_grams())
        
    @extend_schema_field(OpenApiTypes.STR)
    def get_fullname(self, obj):
        return obj.fullname()

class ElaborationsContainersSerializer(serializers.HyperlinkedModelSerializer):
    class Meta:
        model = models.ElaborationsContainers
        fields = ('url', 'id',  'name','elaborations')

class ElaborationsExperiencesSerializer(serializers.HyperlinkedModelSerializer):
    class Meta:
        model = models.ElaborationsExperiences
        fields = ('url', 'id',  'datetime', 'experience', 'elaborations')

class ElaborationsTextsSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.ElaborationsTexts
        fields = ('text', 'elaborations')


class ElaborationsSerializer(serializers.HyperlinkedModelSerializer):
    elaborations_products_in = ElaborationsProductsInThroughSerializer(many=True, read_only=True, source="elaborationsproductsinthrough_set")
    elaborations_containers=ElaborationsContainersSerializer(many=True, read_only=True)
    elaborations_experiences=ElaborationsExperiencesSerializer(many=True, read_only=True)
    elaborations_texts=ElaborationsTextsSerializer(many=False, read_only=True)
    fullname = serializers.SerializerMethodField()

    class Meta:
        model = models.Elaborations
        fields = ('url', 'id', 'diners', 'final_amount', 'fullname', 'recipes', 'elaborations_products_in', 
        'elaborations_containers', 'elaborations_experiences',  'automatic', 'automatic_adaptation_step', 'elaborations_texts')

   
    def get_fullname(self, o):
        return o.fullname()

class RecipesSerializer(serializers.HyperlinkedModelSerializer):
    recipes_links=RecipesLinksSerializer(many=True, read_only=True)
    elaborations= ElaborationsSerializer( many=True, read_only=True)
    elaborated_products = serializers.HyperlinkedRelatedField(
        many=True,
        read_only=True,
        view_name='elaboratedproducts-detail',
    )
    class Meta:
        model = models.Recipes
        fields = ('url', 'id', 'name', 'last', 'datetime', 'obsolete', 'food_types',   'comment', 'valoration', 'guests', 'soon', 'recipes_categories', 'recipes_links', 'elaborations', 'elaborated_products')
        

    def create(self, validated_data):
        request = self.context.get("request")
        validated_data['datetime']=timezone.now()
        validated_data['user']=request.user
        validated_data['last']=timezone.now()
        created=serializers.HyperlinkedModelSerializer.create(self,  validated_data)
        return created
        
         
    def update(self, instance, validated_data):
        validated_data["datetime"]=instance.datetime
        validated_data['user']=instance.user
        validated_data['last']=timezone.now()
        updated=serializers.HyperlinkedModelSerializer.update(self, instance, validated_data)
        return updated

class RecipesLinksTypesSerializer(serializers.HyperlinkedModelSerializer):
    localname = serializers.SerializerMethodField()
    class Meta:
        model = models.RecipesLinksTypes
        fields = ('url', 'id', 'name', 'localname')

    @extend_schema_field(OpenApiTypes.STR)
    def get_localname(self, obj):
        return  _(obj.name)        

class MeasuresTypesSerializer(serializers.HyperlinkedModelSerializer):
    localname = serializers.SerializerMethodField()
    class Meta:
        model = models.MeasuresTypes
        fields = ('url', 'id', 'name', 'localname')

    @extend_schema_field(OpenApiTypes.STR)
    def get_localname(self, obj):
        return  _(obj.name)


class RecipeImportSerializer(serializers.Serializer):
    """
    Serializer for importing recipes via AI using the import_recipe management command.
    Accepts web/YouTube URL or uploaded document file.
    """
    url = serializers.URLField(required=False, allow_blank=True, allow_null=True, help_text=_("Web page or YouTube URL containing the recipe."))
    document = serializers.FileField(required=False, allow_null=True, help_text=_("Uploaded document file (PDF, plain text, Markdown, HTML, JSON)."))
    locale = serializers.CharField(required=False, default="es", max_length=10, help_text=_("Locale code for recipe extraction and translation (default: 'es')."))
    no_elaboration = serializers.BooleanField(required=False, default=False, help_text=_("If True, only creates Recipe and links without automatic Elaboration."))

    def validate(self, attrs):
        """
        Validate that at least one source (url or document) is provided.

        :param attrs: Dictionary of submitted serializer attributes.
        :return: Validated attributes dictionary.
        :raises serializers.ValidationError: If neither url nor document is present.
        """
        url = attrs.get("url")
        document = attrs.get("document")

        if not url and not document:
            raise serializers.ValidationError(
                _("You must provide either 'url' or 'document'.")
            )
        return attrs


    
