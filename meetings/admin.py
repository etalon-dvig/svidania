from django.contrib import admin
from .models import (
    Booking, SlotOccupancy, MeetingOutcome, Rating, CocktailIssue, Blocking, MatchQueue,
)


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ('id', 'status', 'participant_a', 'participant_b', 'venue', 'slot_start',
                    'closed_reason', 'created_at')
    list_filter = ('status', 'closed_reason')
    search_fields = ('participant_a__email', 'participant_b__email')


@admin.register(SlotOccupancy)
class SlotOccupancyAdmin(admin.ModelAdmin):
    list_display = ('venue', 'start_at', 'seq', 'booking')


@admin.register(MeetingOutcome)
class MeetingOutcomeAdmin(admin.ModelAdmin):
    list_display = ('booking', 'outcome', 'reason', 'completed_at')
    list_filter = ('outcome',)


@admin.register(Rating)
class RatingAdmin(admin.ModelAdmin):
    list_display = ('booking', 'participant', 'value', 'created_at')
    list_filter = ('value',)


@admin.register(CocktailIssue)
class CocktailIssueAdmin(admin.ModelAdmin):
    list_display = ('booking', 'venue', 'participant', 'source', 'created_at')
    list_filter = ('source',)


@admin.register(Blocking)
class BlockingAdmin(admin.ModelAdmin):
    list_display = ('account', 'until', 'active', 'reason')
    list_filter = ('active',)


@admin.register(MatchQueue)
class MatchQueueAdmin(admin.ModelAdmin):
    list_display = ('account', 'created_at')
