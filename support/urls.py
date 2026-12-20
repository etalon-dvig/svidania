from django.urls import path

from . import views

urlpatterns = [
    path('threat/<int:booking_id>/', views.threat_report, name='threat_report'),
    path('appeal/', views.appeal_create, name='appeal_create'),
]
