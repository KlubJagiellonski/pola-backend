from django.db import models


class Product(models.Model):
    code = models.TextField(primary_key=True)
    product_name = models.TextField(null=True, blank=True)
    generic_name = models.TextField(null=True, blank=True)
    brands = models.TextField(null=True, blank=True)
    quantity = models.TextField(null=True, blank=True)
    brands_tags = models.TextField(null=True, blank=True)
    categories_tags = models.TextField(null=True, blank=True)
    countries_tags = models.TextField(null=True, blank=True)
    allergens_tags = models.TextField(null=True, blank=True)
    traces_tags = models.TextField(null=True, blank=True)
    ingredients_text = models.TextField(null=True, blank=True)
    nutriscore_grade = models.TextField(null=True, blank=True)
    nova_group = models.IntegerField(null=True, blank=True)
    ecoscore_grade = models.TextField(null=True, blank=True)
    completeness = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    energy_kcal = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    fat = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    saturated_fat = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    carbohydrates = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    sugars = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    fiber = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    proteins = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    salt = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    image_url = models.TextField(null=True, blank=True)
    last_modified_t = models.BigIntegerField(null=True, blank=True)

    class Meta:
        db_table = 'openfoodfacts\".\"product'


class LoadRun(models.Model):
    class Status(models.TextChoices):
        SUCCESS = 'success', 'success'
        FAILED = 'failed', 'failed'

    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    source_file = models.TextField()
    sha256 = models.CharField(max_length=64, null=True, blank=True)
    csv_row_count = models.BigIntegerField(null=True, blank=True)
    pola_code_count = models.BigIntegerField(null=True, blank=True)
    matched_code_count = models.BigIntegerField(null=True, blank=True)
    row_count = models.BigIntegerField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices)
    error = models.TextField(null=True, blank=True)

    class Meta:
        db_table = 'openfoodfacts_import\".\"load_run'
