from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.RunSQL(
            sql=(
                'CREATE SCHEMA IF NOT EXISTS openfoodfacts;\n'
                'CREATE SCHEMA IF NOT EXISTS openfoodfacts_import;'
            ),
            reverse_sql=(
                'DROP SCHEMA IF EXISTS openfoodfacts CASCADE;\n'
                'DROP SCHEMA IF EXISTS openfoodfacts_import CASCADE;'
            ),
        ),
        migrations.CreateModel(
            name='LoadRun',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('started_at', models.DateTimeField()),
                ('finished_at', models.DateTimeField(blank=True, null=True)),
                ('source_file', models.TextField()),
                ('sha256', models.CharField(blank=True, max_length=64, null=True)),
                ('csv_row_count', models.BigIntegerField(blank=True, null=True)),
                ('pola_code_count', models.BigIntegerField(blank=True, null=True)),
                ('matched_code_count', models.BigIntegerField(blank=True, null=True)),
                ('row_count', models.BigIntegerField(blank=True, null=True)),
                (
                    'status',
                    models.CharField(choices=[('success', 'success'), ('failed', 'failed')], max_length=16),
                ),
                ('error', models.TextField(blank=True, null=True)),
            ],
            options={
                'db_table': 'openfoodfacts_import\".\"load_run',
            },
        ),
        migrations.CreateModel(
            name='Product',
            fields=[
                ('code', models.TextField(primary_key=True, serialize=False)),
                ('product_name', models.TextField(blank=True, null=True)),
                ('generic_name', models.TextField(blank=True, null=True)),
                ('brands', models.TextField(blank=True, null=True)),
                ('quantity', models.TextField(blank=True, null=True)),
                ('brands_tags', models.TextField(blank=True, null=True)),
                ('categories_tags', models.TextField(blank=True, null=True)),
                ('countries_tags', models.TextField(blank=True, null=True)),
                ('allergens_tags', models.TextField(blank=True, null=True)),
                ('traces_tags', models.TextField(blank=True, null=True)),
                ('ingredients_text', models.TextField(blank=True, null=True)),
                ('nutriscore_grade', models.TextField(blank=True, null=True)),
                ('nova_group', models.IntegerField(blank=True, null=True)),
                ('ecoscore_grade', models.TextField(blank=True, null=True)),
                ('completeness', models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True)),
                ('energy_kcal', models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True)),
                ('fat', models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True)),
                ('saturated_fat', models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True)),
                ('carbohydrates', models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True)),
                ('sugars', models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True)),
                ('fiber', models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True)),
                ('proteins', models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True)),
                ('salt', models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True)),
                ('image_url', models.TextField(blank=True, null=True)),
                ('last_modified_t', models.BigIntegerField(blank=True, null=True)),
            ],
            options={
                'db_table': 'openfoodfacts\".\"product',
            },
        ),
        migrations.RunSQL(
            sql=(
                'CREATE TABLE openfoodfacts_import.product_template '
                '(LIKE openfoodfacts.product INCLUDING DEFAULTS);\n'
                'ALTER TABLE openfoodfacts_import.product_template ADD PRIMARY KEY (code);'
            ),
            reverse_sql='DROP TABLE IF EXISTS openfoodfacts_import.product_template',
        ),
    ]
