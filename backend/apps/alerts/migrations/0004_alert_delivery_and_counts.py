from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('alerts', '0003_alertrecipient_created_at_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='alert',
            name='total_recipients',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='alert',
            name='succeeded_count',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='alert',
            name='failed_count',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AlterField(
            model_name='alert',
            name='recipient_phone',
            field=models.CharField(blank=True, default='', max_length=32),
        ),
        migrations.CreateModel(
            name='AlertDelivery',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('recipient_phone', models.CharField(db_index=True, max_length=32)),
                ('recipient_name', models.CharField(blank=True, max_length=150)),
                ('channel', models.CharField(default='sms', max_length=16)),
                ('language', models.CharField(default='en', max_length=8)),
                ('message_text', models.TextField(blank=True)),
                ('status', models.CharField(choices=[('pending', 'Pending'), ('sent', 'Sent'), ('failed', 'Failed')], default='pending', max_length=16)),
                ('sandbox_message_id', models.CharField(blank=True, max_length=255, null=True)),
                ('error_message', models.TextField(blank=True)),
                ('sent_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('alert', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='deliveries', to='alerts.alert')),
            ],
            options={
                'ordering': ['status', '-created_at'],
                'indexes': [
                    models.Index(fields=['alert', 'status'], name='alerts_alert_alert_i_a22e8a_idx'),
                    models.Index(fields=['recipient_phone'], name='alerts_alert_recipie_9f430b_idx'),
                ],
            },
        ),
    ]
