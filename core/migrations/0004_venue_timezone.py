from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0003_venue_account_hours_and_closed_slots'),
    ]

    operations = [
        migrations.AddField(
            model_name='venue',
            name='timezone',
            field=models.CharField(default='Asia/Yekaterinburg', max_length=64, verbose_name='Часовой пояс'),
        ),
    ]
