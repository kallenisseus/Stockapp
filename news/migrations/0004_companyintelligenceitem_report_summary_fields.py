from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("news", "0003_globalintelligenceitem"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyintelligenceitem",
            name="report_excerpt",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="companyintelligenceitem",
            name="report_summary",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="companyintelligenceitem",
            name="report_summary_generated_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
