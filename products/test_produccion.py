"""BE-069: settings de producción (spec despliegue-beta R4, E3) y copia de backups fuera del servidor (R5, E6)."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

BASE_DIR = Path(settings.BASE_DIR)

# Carga `settings.prod` en un proceso aparte y sin leer `.env`: el test solo ve las variables que él define.
_CARGAR_PROD = """
import json, environ
environ.Env.read_env = lambda *args, **kwargs: None
import settings.prod as s
nombres = ['DEBUG', 'ALLOWED_HOSTS', 'SECURE_PROXY_SSL_HEADER', 'SESSION_COOKIE_SECURE', 'CSRF_COOKIE_SECURE',
           'SECURE_SSL_REDIRECT', 'SECURE_HSTS_SECONDS', 'LOGGING']
print(json.dumps({n: getattr(s, n, None) for n in nombres}))
"""

_LOGUEAR_PROD = """
import environ
environ.Env.read_env = lambda *args, **kwargs: None
import django, logging
django.setup()
logging.getLogger('products.pipeline').info('mensaje-app')
logging.getLogger('django.request').error('mensaje-request')
"""


def _entorno_prod(**extra):
    base = {'PATH': os.environ['PATH'], 'SECRET_KEY': 'x' * 64, 'ALLOWED_HOSTS': 'api.ejemplo.test,django-internal',
            'DB_NAME': 'n', 'DB_USER': 'u', 'DB_PASSWORD': 'p', 'HOST': 'h', 'PORT': '5432',
            'DJANGO_SETTINGS_MODULE': 'settings.prod'}
    base.update(extra)
    return base


def _python(codigo, **extra):
    return subprocess.run([sys.executable, '-c', codigo], cwd=BASE_DIR, env=_entorno_prod(**extra),
                          capture_output=True, text=True, timeout=60)


class SettingsProdBE069Tests(SimpleTestCase):
    def cargar(self, **extra):
        r = _python(_CARGAR_PROD, **extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_r4_valores_por_defecto(self):
        s = self.cargar()
        self.assertFalse(s['DEBUG'])
        self.assertEqual(s['ALLOWED_HOSTS'], ['api.ejemplo.test', 'django-internal'])
        self.assertEqual(s['SECURE_PROXY_SSL_HEADER'], ['HTTP_X_FORWARDED_PROTO', 'https'])
        self.assertTrue(s['SESSION_COOKIE_SECURE'])
        self.assertTrue(s['CSRF_COOKIE_SECURE'])

    def test_r4_sin_redireccion_ni_hsts_por_defecto(self):
        # El scraper y el Next local llaman por http en la red interna: una redirección los rompería.
        s = self.cargar()
        self.assertFalse(s['SECURE_SSL_REDIRECT'])
        self.assertEqual(s['SECURE_HSTS_SECONDS'], 0)

    def test_r4_interruptores_por_variable(self):
        s = self.cargar(DJANGO_SECURE_COOKIES='False', DJANGO_SECURE_SSL_REDIRECT='True',
                        DJANGO_SECURE_HSTS_SECONDS='3600')
        self.assertFalse(s['SESSION_COOKIE_SECURE'])  # admin por túnel con un navegador sin excepción de localhost
        self.assertFalse(s['CSRF_COOKIE_SECURE'])
        self.assertTrue(s['SECURE_SSL_REDIRECT'])
        self.assertEqual(s['SECURE_HSTS_SECONDS'], 3600)

    def test_r4_allowed_hosts_explicito(self):
        for valor in ('*', 'api.ejemplo.test,*', ''):
            with self.subTest(valor=valor):
                r = _python(_CARGAR_PROD, ALLOWED_HOSTS=valor)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn('ALLOWED_HOSTS', r.stderr)

    def test_r4_logs_a_stdout(self):
        r = _python(_LOGUEAR_PROD)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('mensaje-app', r.stdout)
        self.assertIn('mensaje-request', r.stdout)


class CookiesJwtBE069Tests(APITestCase):
    def pedir_token(self):
        User.objects.create_user(username='u1', password='clave-de-prueba-123')
        return self.client.post(reverse('get_token'), {'username': 'u1', 'password': 'clave-de-prueba-123'})

    @override_settings(SESSION_COOKIE_SECURE=True)
    def test_r4_cookie_jwt_secure_en_produccion(self):
        r = self.pedir_token()
        self.assertTrue(r.cookies['access_token']['secure'])
        r2 = self.client.post(reverse('refresh'), {'refresh': r.data['refresh']})
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.cookies['refresh_token']['secure'])


# --- R5: backup/backup.sh con dobles de pg_dump, pg_restore y aws (sin PostgreSQL ni red) ----------------------------

_PG_DUMP = """#!/bin/bash
for a in "$@"; do case "$a" in --file=*) echo dump > "${a#--file=}";; esac; done
"""
_PG_RESTORE = """#!/bin/bash
exit ${FAKE_RESTORE_EXIT:-0}
"""
_AWS = """#!/bin/bash
echo "$*" >> "$FAKE_AWS_LOG"
[ "${FAKE_AWS_EXIT:-0}" = "0" ] || echo "upload failed: AccessDenied (doble)" >&2
exit ${FAKE_AWS_EXIT:-0}
"""


class BackupS3BE069Tests(SimpleTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.bin = self.raiz / 'bin'
        self.dumps = self.raiz / 'backups'
        self.bin.mkdir()
        self.log_aws = self.raiz / 'aws.log'
        for nombre, cuerpo in (('pg_dump', _PG_DUMP), ('pg_restore', _PG_RESTORE), ('aws', _AWS)):
            (self.bin / nombre).write_text(cuerpo)
            (self.bin / nombre).chmod(0o755)

    def correr(self, **extra):
        return self.correr_modo(None, **extra)

    def correr_modo(self, modo, **extra):
        env = {'PATH': f"{self.bin}:{os.environ['PATH']}", 'PGDATABASE': 'cf', 'PGUSER': 'u', 'PGHOST': 'h',
               'BACKUP_DIR': str(self.dumps), 'FAKE_AWS_LOG': str(self.log_aws)}
        env.update(extra)
        comando = ['bash', str(BASE_DIR / 'backup' / 'backup.sh')] + ([modo] if modo else [])
        return subprocess.run(comando, env=env, capture_output=True, text=True, timeout=60)

    def archivos(self):
        return sorted(p.name for p in self.dumps.iterdir())

    def dumps_locales(self):
        return [n for n in self.archivos() if n.endswith('.dump')]

    def llamadas_aws(self):
        return self.log_aws.read_text().splitlines() if self.log_aws.exists() else []

    def test_r5_sin_variable_no_llama_a_aws(self):
        for extra in ({}, {'BACKUP_S3_URI': ''}):
            with self.subTest(extra=extra):
                r = self.correr(**extra)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.llamadas_aws(), [])
                self.assertNotIn('S3', r.stdout + r.stderr)

    def test_e6_sube_el_dump_valido(self):
        for uri in ('s3://bucket-prueba', 's3://bucket-prueba/'):
            with self.subTest(uri=uri):
                r = self.correr(BACKUP_S3_URI=uri)
                self.assertEqual(r.returncode, 0, r.stderr)
                dump = self.dumps_locales()[-1]
                ultima = self.llamadas_aws()[-1]
                self.assertIn(f'{self.dumps}/{dump} s3://bucket-prueba/{dump}', ultima)
                self.assertTrue(ultima.startswith('s3 cp '))

    def test_r5_fallo_de_subida_conserva_el_dump_y_se_ve(self):
        r = self.correr(BACKUP_S3_URI='s3://bucket-prueba/', FAKE_AWS_EXIT='1')
        self.assertEqual(r.returncode, 4)
        self.assertIn('ERROR', r.stderr)
        self.assertIn('S3', r.stderr)
        self.assertIn('AccessDenied', r.stderr)
        self.assertEqual(len(self.archivos()), 1)
        self.assertTrue(self.archivos()[0].endswith('.dump'))

    def test_r5_uri_invalida_falla_sin_borrar_el_dump(self):
        r = self.correr(BACKUP_S3_URI='bucket-sin-esquema')
        self.assertEqual(r.returncode, 4)
        self.assertEqual(self.llamadas_aws(), [])
        self.assertEqual(len(self.archivos()), 1)

    def test_r5_dump_invalido_no_se_sube(self):
        r = self.correr(BACKUP_S3_URI='s3://bucket-prueba/', FAKE_RESTORE_EXIT='1')
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.llamadas_aws(), [])
        self.assertEqual(self.archivos(), [])

    def test_r5_la_retencion_corre_aunque_falle_la_subida(self):
        self.dumps.mkdir()
        viejo = self.dumps / 'cf-20200101T000000Z.dump'
        viejo.write_text('viejo')
        os.utime(viejo, (1_577_836_800, 1_577_836_800))
        r = self.correr(BACKUP_S3_URI='s3://bucket-prueba/', FAKE_AWS_EXIT='1')
        self.assertEqual(r.returncode, 4)
        self.assertFalse(viejo.exists())
        self.assertEqual(len(self.dumps_locales()), 1)
