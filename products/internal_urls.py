from django.urls import path

from .views import ScrapeRunCloseView

# Interno: nginx lo bloquea desde afuera (deploy/nginx/default.conf). Montado en /api/v1/internal/.
urlpatterns = [
    path('scrape-runs/<int:run_id>/close/', ScrapeRunCloseView.as_view(), name='scrape-run-close'),
]
