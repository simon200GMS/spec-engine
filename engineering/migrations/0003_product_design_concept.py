from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("engineering", "0002_add_content_to_project_file"),
        ("specs", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductDesignConcept",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=200)),
                ("style", models.CharField(blank=True, max_length=300)),
                ("rationale", models.TextField(blank=True)),
                ("front_layout", models.TextField(blank=True)),
                ("back_layout", models.TextField(blank=True)),
                ("side_layout", models.TextField(blank=True)),
                ("component_placement", models.JSONField(blank=True, default=dict)),
                ("button_placement", models.JSONField(blank=True, default=list)),
                ("speaker_placement", models.JSONField(blank=True, default=dict)),
                ("screen_placement", models.JSONField(blank=True, default=dict)),
                ("port_placement", models.JSONField(blank=True, default=list)),
                ("battery_door", models.JSONField(blank=True, default=dict)),
                ("pcb_mounting", models.JSONField(blank=True, default=list)),
                ("screw_bosses", models.JSONField(blank=True, default=list)),
                ("outer_width_mm", models.FloatField()),
                ("outer_depth_mm", models.FloatField()),
                ("outer_height_mm", models.FloatField()),
                ("wall_mm", models.FloatField(default=2.5)),
                ("material_suggestion", models.CharField(blank=True, max_length=300)),
                ("manufacturing_notes", models.TextField(blank=True)),
                ("is_selected", models.BooleanField(default=False)),
                ("is_stale", models.BooleanField(default=False)),
                ("stale_reason", models.TextField(blank=True)),
                ("component_hash", models.CharField(blank=True, max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("generated_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="design_concepts", to="specs.product")),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
