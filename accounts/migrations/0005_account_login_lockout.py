from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0004_account_contacts_consent_at'),
    ]

    operations = [
        migrations.AddField(
            model_name='account',
            name='failed_logins',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='account',
            name='locked_until',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
