from django.contrib import admin
from .models import LedgerEntry


@admin.register(LedgerEntry)
class LedgerEntryAdmin(admin.ModelAdmin):
    list_display = ('account', 'type', 'parts', 'amount_rub', 'created_at')
    list_filter = ('type',)
