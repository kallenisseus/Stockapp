from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("search", "0002_company_website"),
    ]

    operations = [
        migrations.AddField(
            model_name="company",
            name="last_intelligence_check_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
