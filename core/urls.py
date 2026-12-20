from django.urls import path

from . import views

urlpatterns = [
    path('venue/login/', views.venue_login, name='venue_login'),
    path('venue/logout/', views.venue_logout, name='venue_logout'),
    path('venue/', views.venue_cabinet, name='venue_cabinet'),
    path('venue/booking/<int:booking_id>/confirm-no-show/', views.venue_confirm_no_show_view, name='venue_confirm_no_show'),
    path('venue/booking/<int:booking_id>/nobody-came/', views.venue_nobody_came_view, name='venue_nobody_came'),
    path('venue/settings/', views.venue_settings, name='venue_settings'),
]
