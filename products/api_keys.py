"""
Autenticación y cuotas por API key (spec api-keys, BE-067).

- `ApiKeyAuthentication`: lee `X-Api-Key`, busca por prefijo y compara el hash (R2). Cualquier clave ausente, mal
  formada, inexistente, revocada o vencida da el **mismo** 401 (E2, B1, D2) y cuenta contra el límite `anon` por IP (B4).
- `ApiKeyRateThrottle`: identidad = `id` de la clave, cuota según su `tier` (R3, D3).
"""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed, Throttled
from rest_framework.throttling import SimpleRateThrottle

from .models import ApiKey

INVALID_KEY_MESSAGE = 'Invalid or missing API key.'
LAST_USED_RESOLUTION = timedelta(minutes=1)  # R6


class _FailedKeyThrottle(SimpleRateThrottle):
    """
    B4: los intentos fallidos cuentan por IP con el límite `anon` (no es un oráculo de fuerza bruta). No usa
    `AnonRateThrottle` porque este lee `request.user`, que aquí aún se está resolviendo.
    """
    scope = 'anon'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class ApiKeyAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return 'Api-Key'

    def authenticate(self, request):
        key = request.META.get(settings.API_KEY_CUSTOM_HEADER, '')
        api_key = self._lookup(key.strip()) if key and key == key.strip() else None
        if api_key is None:
            throttle = _FailedKeyThrottle()
            if not throttle.allow_request(request, None):
                raise Throttled(wait=throttle.wait())
            raise AuthenticationFailed(INVALID_KEY_MESSAGE)
        self._touch(api_key)
        request.api_key_prefix = api_key.prefix  # R7: los logs usan el prefijo, nunca la clave
        return (AnonymousUser(), api_key)  # request.auth = la clave

    @staticmethod
    def _lookup(key):
        if '.' not in key:
            return None
        try:
            api_key = ApiKey.objects.get_from_key(key)
        except ApiKey.DoesNotExist:
            return None
        return None if api_key.has_expired else api_key  # B3: se compara en UTC (timezone.now())

    @staticmethod
    def _touch(api_key):
        now = timezone.now()
        if api_key.last_used_at is None or now - api_key.last_used_at >= LAST_USED_RESOLUTION:
            ApiKey.objects.filter(pk=api_key.pk).update(last_used_at=now)
            api_key.last_used_at = now


class ApiKeyRateThrottle(SimpleRateThrottle):
    scope = 'api_key'

    def __init__(self):  # la cuota depende de la clave, se resuelve en allow_request
        pass

    def allow_request(self, request, view):
        api_key = request.auth
        if not isinstance(api_key, ApiKey):
            return True
        self.rate = settings.API_KEY_THROTTLE_RATES[api_key.tier]
        self.num_requests, self.duration = self.parse_rate(self.rate)
        return super().allow_request(request, view)

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': request.auth.pk}
