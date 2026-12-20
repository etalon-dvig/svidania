import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0006_account_telegram_chat_id_alter_account_email_and_more'),
        ('core', '0003_venue_account_hours_and_closed_slots'),
        ('meetings', '0002_reschedule_proposer_and_active_constraints'),
    ]

    operations = [
        migrations.AddField(
            model_name='booking',
            name='closed_reason',
            field=models.CharField(blank=True, default='', max_length=30),
        ),
        migrations.AddField(
            model_name='booking',
            name='late_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='booking',
            name='late_participant',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='+', to='accounts.account',
            ),
        ),
        migrations.AddField(
            model_name='booking',
            name='mutual_cancel_proposer',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='+', to='accounts.account',
            ),
        ),
        migrations.AddField(
            model_name='booking',
            name='mutual_cancel_requested_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='booking',
            name='no_show_participant',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='+', to='accounts.account',
            ),
        ),
        migrations.AddField(
            model_name='booking',
            name='no_show_reported_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='booking',
            name='no_show_reported_by',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='+', to='accounts.account',
            ),
        ),
        migrations.AlterField(
            model_name='booking',
            name='status',
            field=models.CharField(
                choices=[
                    ('PENDING', 'Ожидает'),
                    ('PROPOSED', 'Предложено время'),
                    ('CONFIRMED', 'Подтверждено'),
                    ('CANCELLED', 'Отменено'),
                    ('COMPLETED', 'Состоялось'),
                    ('NOT_HELD', 'Не состоялось'),
                ],
                default='PENDING',
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name='meetingoutcome',
            name='reason',
            field=models.CharField(blank=True, default='', max_length=30),
        ),
        migrations.CreateModel(
            name='CocktailIssue',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('source', models.CharField(
                    choices=[('HELD', 'Обоюдная явка'), ('SOLO', 'Неявка одного участника')], max_length=20,
                )),
                ('created_by', models.CharField(blank=True, default='', max_length=64)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('booking', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='cocktail_issues', to='meetings.booking',
                )),
                ('participant', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='cocktail_issues', to='accounts.account',
                )),
                ('venue', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='cocktail_issues', to='core.venue',
                )),
            ],
        ),
        migrations.CreateModel(
            name='Rating',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('value', models.CharField(
                    choices=[('LIKED', 'Понравилось'), ('DISLIKED', 'Не понравилось'), ('UNRATED', 'Не оценивать')],
                    max_length=20,
                )),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('booking', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='ratings', to='meetings.booking',
                )),
                ('participant', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='ratings', to='accounts.account',
                )),
            ],
        ),
        migrations.DeleteModel(
            name='AnswerRecord',
        ),
        migrations.AddConstraint(
            model_name='cocktailissue',
            constraint=models.UniqueConstraint(fields=('booking', 'participant'), name='uniq_cocktail_per_booking_participant'),
        ),
        migrations.AddConstraint(
            model_name='rating',
            constraint=models.UniqueConstraint(fields=('booking', 'participant'), name='uniq_rating_per_participant'),
        ),
    ]
