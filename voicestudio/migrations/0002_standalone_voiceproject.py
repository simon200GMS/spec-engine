from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("voicestudio", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # 1. Create VoiceProject
        migrations.CreateModel(
            name="VoiceProject",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=200)),
                ("description", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="voice_projects",
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={"ordering": ["-updated_at"]},
        ),
        # 2. Make VoicePrompt.project nullable
        migrations.AlterField(
            model_name="voiceprompt",
            name="project",
            field=models.ForeignKey(
                blank=True, null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="voice_prompts",
                to="specs.product",
            ),
        ),
        # 3. Add VoicePrompt.voice_project FK
        migrations.AddField(
            model_name="voiceprompt",
            name="voice_project",
            field=models.ForeignKey(
                blank=True, null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="prompts",
                to="voicestudio.voiceproject",
            ),
        ),
        # 4. Make VoiceSettings.project nullable
        migrations.AlterField(
            model_name="voicesettings",
            name="project",
            field=models.OneToOneField(
                blank=True, null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="voice_settings",
                to="specs.product",
            ),
        ),
        # 5. Add VoiceSettings.voice_project OneToOne
        migrations.AddField(
            model_name="voicesettings",
            name="voice_project",
            field=models.OneToOneField(
                blank=True, null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="settings",
                to="voicestudio.voiceproject",
            ),
        ),
    ]
