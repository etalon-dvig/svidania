from datetime import time

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0006_account_telegram_chat_id_alter_account_email_and_more'),
        ('core', '0002_venueapplication_offer'),
    ]

    operations = [
        migrations.AddField(
            model_name='venue',
            name='account',
            field=models.OneToOneField(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='venue', to='accounts.account',
            ),
        ),
        migrations.AddField(
            model_name='venue',
            name='close_time',
            field=models.TimeField(default=time(23, 0)),
        ),
        migrations.AddField(
            model_name='venue',
            name='open_time',
            field=models.TimeField(default=time(10, 0)),
        ),
        migrations.AlterField(
            model_name='venue',
            name='address',
            field=models.CharField(blank=True, default='', max_length=300),
        ),
        migrations.AlterField(
            model_name='venue',
            name='city',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='venues', to='core.city',
            ),
        ),
        migrations.CreateModel(
            name='VenueClosedSlot',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('weekday', models.PositiveSmallIntegerField()),
                ('time', models.TimeField()),
                ('venue', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='closed_slots', to='core.venue',
                )),
            ],
            options={
                'ordering': ['weekday', 'time'],
            },
        ),
        migrations.AddConstraint(
            model_name='venueclosedslot',
            constraint=models.UniqueConstraint(fields=('venue', 'weekday', 'time'), name='uniq_venue_closed_slot'),
        ),
    ]
