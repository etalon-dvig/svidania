import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('meetings', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='booking',
            name='reschedule_proposer',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='+',
                to='accounts.account',
            ),
        ),
        migrations.AddConstraint(
            model_name='booking',
            constraint=models.UniqueConstraint(
                condition=models.Q(('status__in', ['PENDING', 'PROPOSED', 'CONFIRMED'])),
                fields=('participant_a',),
                name='uniq_active_booking_as_a',
            ),
        ),
        migrations.AddConstraint(
            model_name='booking',
            constraint=models.UniqueConstraint(
                condition=models.Q(('status__in', ['PENDING', 'PROPOSED', 'CONFIRMED'])),
                fields=('participant_b',),
                name='uniq_active_booking_as_b',
            ),
        ),
    ]
