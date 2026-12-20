from django.urls import path

from . import views

urlpatterns = [
    path('', views.landing, name='landing'),
    path('meetings/', views.meetings_page, name='meetings'),
    path('account/', views.account_page, name='account'),
    path('offer/', views.offer_page, name='offer'),
    path('contacts/', views.contacts_page, name='contacts_page'),
    path('partner/', views.partner_apply, name='partner_apply'),

    path('login/', views.login, name='login'),
    path('register/', views.register, name='register'),
    path('verify/', views.verify_email, name='verify_email'),
    path('password-reset/', views.password_reset, name='password_reset'),
    path('password-reset/verify/', views.password_reset_verify, name='password_reset_verify'),
    path('logout/', views.logout_view, name='logout'),

    # Прежние защищённые маршруты (обратная совместимость)
    path('app/', views.home, name='app_home'),
    path('app/profile/', views.profile, name='profile'),
    path('app/contacts/', views.contacts, name='contacts'),
]
