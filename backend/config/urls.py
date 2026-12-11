"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import include, path
from ninja import NinjaAPI
from ninja.errors import HttpError
from ninja.utils import check_csrf

from apps.accounts.api import (
    router as account_router,
)
from apps.accounts.gdpr import router as gdpr_router
from apps.accounts.google import router as google_router
from apps.accounts.two_factor_api import router as two_factor_router
from apps.core.api import (
    router as core_router,
)
from apps.game.api import router as game_router
from apps.realtime.api import (
    router as realtime_router,
)


def csrf_protect(request):
    if check_csrf(request):
        raise HttpError(403, "CSRF check Failed")
    return True


api = NinjaAPI()
api.add_router("", core_router)
api.add_router("/auth", account_router, auth=csrf_protect)
api.add_router("/auth/google", google_router)
api.add_router("/auth/2fa", two_factor_router, auth=csrf_protect)
api.add_router("/account", gdpr_router, auth=csrf_protect)
api.add_router("/matches", game_router)
api.add_router("/realtime", realtime_router)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", api.urls),
    # Exposes GET /metrics for Prometheus (internal only, never proxied by Nginx).
    path("", include("django_prometheus.urls")),
]
