from django.core.exceptions import ImproperlyConfigured

from .base import *
from myproject.env import BASE_DIR, env

env.read_env(os.path.join(BASE_DIR,'.env'))

DEBUG = env.bool('DJANGO_DEBUG', default=False)

# BE-069 (spec despliegue-beta R4): hosts explícitos; sin comodín `*` ni lista vacía.
ALLOWED_HOSTS = env.list('ALLOWED_HOSTS')
if not ALLOWED_HOSTS or '*' in ALLOWED_HOSTS:
    raise ImproperlyConfigured('ALLOWED_HOSTS debe listar los hosts, sin "*" ni vacío.')

# nginx termina el TLS y manda `X-Forwarded-Proto`; tiene que fijarlo él (nunca pasar el del cliente).
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Cookies solo por https. El admin se usa por túnel SSH en http://127.0.0.1: Chrome y Firefox aceptan cookies `Secure`
# en loopback; con un navegador que no, poner DJANGO_SECURE_COOKIES=False solo en el servicio temporal del admin.
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = env.bool('DJANGO_SECURE_COOKIES', default=True)

# Apagados a propósito; `check --deploy` avisa W008 y W004:
# - W008 (SECURE_SSL_REDIRECT): el Next local, el scraper (django-internal) y el túnel del admin llaman por http en la
#   red interna y una redirección los rompería. Desde internet, el https lo exigen Cloudflare y nginx (solo 443).
SECURE_SSL_REDIRECT = env.bool('DJANGO_SECURE_SSL_REDIRECT', default=False)
# - W004 (HSTS): lo recuerda el navegador y es difícil de revertir; el navegador no habla con Django (BFF) y el
#   dominio se gestiona en Cloudflare, donde se activa HSTS si se quiere.
SECURE_HSTS_SECONDS = env.int('DJANGO_SECURE_HSTS_SECONDS', default=0)

# Logs a stdout (R4): los recoge Docker. Reemplaza el handler de Django que solo escribe con DEBUG=True.
LOG_LEVEL = env('DJANGO_LOG_LEVEL', default='INFO')
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'linea': {'format': '%(asctime)s %(levelname)s %(name)s %(message)s'}},
    'handlers': {'stdout': {'class': 'logging.StreamHandler', 'stream': 'ext://sys.stdout', 'formatter': 'linea'}},
    'root': {'handlers': ['stdout'], 'level': LOG_LEVEL},
    'loggers': {'django': {'handlers': ['stdout'], 'level': LOG_LEVEL, 'propagate': False}},
}

# Sin CORS (BE-003, B-71): el navegador nunca llama a Django, solo el servidor de Next (BFF, ADR 0004).

DATABASES = {
   "default": {
       "ENGINE": "django.db.backends.postgresql",
       "NAME": env('DB_NAME'),
       "USER": env('DB_USER'),
       "PASSWORD": env('DB_PASSWORD'),
       "HOST": env('HOST'),
       "PORT": env('PORT'),
   }
}



