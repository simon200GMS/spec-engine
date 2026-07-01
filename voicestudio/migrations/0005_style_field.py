from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("voicestudio", "0004_api_key_field"),
    ]

    operations = [
        migrations.AddField(
            model_name="voicesettings",
            name="style",
            field=models.FloatField(default=0.5),
        ),
        migrations.AlterField(
            model_name="voicesettings",
            name="stability",
            field=models.FloatField(default=0.3),
        ),
    ]
