from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("engineering", "0003_product_design_concept"),
        ("specs", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # InternalLayoutPlan
        migrations.CreateModel(
            name="InternalLayoutPlan",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("component_positions", models.JSONField(blank=True, default=dict)),
                ("mounting_requirements", models.JSONField(blank=True, default=list)),
                ("internal_clearances", models.JSONField(blank=True, default=dict)),
                ("estimated_width_mm", models.FloatField()),
                ("estimated_depth_mm", models.FloatField()),
                ("estimated_height_mm", models.FloatField()),
                ("space_utilization_pct", models.FloatField(default=0)),
                ("layout_notes", models.TextField(blank=True)),
                ("component_hash", models.CharField(blank=True, max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("generated_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("project", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="internal_layout", to="specs.product")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        # ProductRender
        migrations.CreateModel(
            name="ProductRender",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("view_type", models.CharField(choices=[("front", "Front"), ("side", "Side"), ("isometric", "Isometric")], default="front", max_length=20)),
                ("image_data", models.BinaryField()),
                ("image_format", models.CharField(default="svg+xml", max_length=20)),
                ("prompt_used", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("concept", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="renders", to="engineering.productdesignconcept")),
            ],
            options={"ordering": ["view_type"]},
        ),
        # DesignImpactEvent
        migrations.CreateModel(
            name="DesignImpactEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("component_category", models.CharField(max_length=50)),
                ("change_description", models.TextField()),
                ("affected_layout", models.BooleanField(default=False)),
                ("affected_concepts", models.BooleanField(default=False)),
                ("affected_enclosure", models.BooleanField(default=False)),
                ("resolved", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="design_impact_events", to="specs.product")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        # FK from ProductDesignConcept → InternalLayoutPlan
        migrations.AddField(
            model_name="productdesignconcept",
            name="layout_plan",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="concepts", to="engineering.internallayoutplan"),
        ),
    ]
