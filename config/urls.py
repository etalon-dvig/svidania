from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('accounts.urls')),
    path('', include('meetings.urls')),
    path('', include('support.urls')),
    path('', include('core.urls')),
]

# Раздача собранной статики (STATIC_ROOT). Нужна, чтобы /static/ работал за gunicorn
# (без runserver и без отдельного статик-сервера). Для большего трафика замени на WhiteNoise.
urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
