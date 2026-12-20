from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('accounts.urls')),
    path('', include('meetings.urls')),
    path('', include('support.urls')),
    path('', include('core.urls')),
]
