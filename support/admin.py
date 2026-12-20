from django.contrib import admin
from .models import Appeal, ThreatSignal, NotificationEvent, AuditLog


@admin.register(Appeal)
class AppealAdmin(admin.ModelAdmin):
    list_display = ('account', 'type', 'status', 'created_at')
    list_filter = ('type', 'status')


@admin.register(ThreatSignal)
class ThreatSignalAdmin(admin.ModelAdmin):
    list_display = ('case_number', 'account', 'booking', 'status', 'created_at')


@admin.register(NotificationEvent)
class NotificationEventAdmin(admin.ModelAdmin):
    list_display = ('type', 'channel', 'recipient_id', 'status', 'attempts', 'created_at')
    list_filter = ('channel', 'status')


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('action', 'entity', 'entity_id', 'created_at')
