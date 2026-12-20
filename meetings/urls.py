from django.urls import path

from . import views

urlpatterns = [
    path('matching/start/', views.matching_start, name='matching_start'),
    path('matching/stop/', views.matching_stop, name='matching_stop'),
    path('booking/<int:booking_id>/', views.booking_detail, name='booking_detail'),
    path('booking/<int:booking_id>/propose/', views.propose, name='propose'),
    path('booking/<int:booking_id>/confirm/', views.confirm, name='booking_confirm'),
    path('booking/<int:booking_id>/cancel/', views.cancel, name='booking_cancel'),
    path('booking/<int:booking_id>/mutual-cancel/', views.mutual_cancel_propose, name='mutual_cancel_propose'),
    path('booking/<int:booking_id>/mutual-cancel/confirm/', views.mutual_cancel_confirm, name='mutual_cancel_confirm'),
    path('booking/<int:booking_id>/late/', views.mark_late, name='mark_late'),
    path('booking/<int:booking_id>/no-show/', views.report_no_show, name='report_no_show'),
    path('booking/<int:booking_id>/rate/', views.rate, name='rate'),
    path('booking/<int:booking_id>/reschedule/', views.reschedule, name='reschedule'),
    path('booking/<int:booking_id>/reschedule/confirm/', views.reschedule_confirm, name='reschedule_confirm'),
    path('booking/<int:booking_id>/repeat/', views.repeat_request, name='repeat_request'),
]
