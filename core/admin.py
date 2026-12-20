from django.contrib import admin
from .models import City, Venue, VenueApplication, Offer, VenueClosedSlot


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ('name',)


@admin.register(Venue)
class VenueAdmin(admin.ModelAdmin):
    list_display = ('name', 'city', 'account', 'open_time', 'close_time', 'tables_count', 'rate', 'paused')
    list_filter = ('city', 'paused')
    search_fields = ('name', 'account__email')


@admin.register(VenueClosedSlot)
class VenueClosedSlotAdmin(admin.ModelAdmin):
    list_display = ('venue', 'weekday', 'time')
    list_filter = ('venue', 'weekday')


@admin.register(VenueApplication)
class VenueApplicationAdmin(admin.ModelAdmin):
    list_display = ('name', 'city', 'admin_name', 'admin_phone', 'status', 'created_at')
    list_filter = ('status', 'city', 'created_at')
    search_fields = ('name', 'legal_name', 'inn', 'admin_name', 'admin_phone')
    readonly_fields = ('created_at',)
    date_hierarchy = 'created_at'


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ('kind', 'edition_date', 'is_current', 'created_at')
    list_filter = ('kind', 'is_current')
    readonly_fields = ('created_at',)
    actions = ('make_current',)

    @admin.action(description='Сделать актуальной редакцией своего вида')
    def make_current(self, request, queryset):
        for offer in queryset:
            Offer.objects.filter(kind=offer.kind).update(is_current=False)
            offer.is_current = True
            offer.save(update_fields=['is_current'])
        self.message_user(request, 'Актуальные редакции обновлены')
