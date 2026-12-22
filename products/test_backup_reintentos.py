"""BE-077: reintento de los dumps que no llegaron a S3 (spec despliegue-beta R5), con dobles y sin red."""
import os
import subprocess
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from products.test_produccion import BASE_DIR, BackupS3BE069Tests

S3 = 's3://bucket-prueba/'

# `aws` que falla mientras el nombre del archivo contenga FAKE_AWS_FALLA.
_AWS_SELECTIVO = """#!/bin/bash
echo "$*" >> "$FAKE_AWS_LOG"
if [ -n "${FAKE_AWS_FALLA:-}" ] && [[ "$*" == *"$FAKE_AWS_FALLA"* ]]; then echo "upload failed (doble)" >&2; exit 1; fi
exit 0
"""
# `sleep` que no espera: anota los segundos y detiene el loop en la segunda espera diaria (las largas).
_SLEEP = """#!/bin/bash
echo "$1" >> "$FAKE_SLEEP_LOG"
if [ "$1" -gt 3600 ] && [ "$(awk '$1 > 3600' "$FAKE_SLEEP_LOG" | wc -l)" -ge 2 ]; then kill "$PPID"; fi
"""
# `backup.sh` que devuelve los códigos de FAKE_BACKUP_CODIGOS en orden (y repite el último).
_BACKUP = """#!/bin/bash
echo "${1:-dump}" >> "$FAKE_BACKUP_LOG"
codigos=($FAKE_BACKUP_CODIGOS)
i=$(( $(wc -l < "$FAKE_BACKUP_LOG") - 1 ))
[ "$i" -lt "${#codigos[@]}" ] || i=$(( ${#codigos[@]} - 1 ))
exit "${codigos[$i]}"
"""


class BaseBackup(BackupS3BE069Tests):
    """Reutiliza los dobles de BE-069; los tests heredados no se repiten aquí."""

    def doble(self, nombre, cuerpo):
        (self.bin / nombre).write_text(cuerpo)
        (self.bin / nombre).chmod(0o755)

    def dump_local(self, nombre, *, subido=False, viejo=False):
        self.dumps.mkdir(exist_ok=True)
        ruta = self.dumps / nombre
        ruta.write_text('dump')
        if viejo:
            os.utime(ruta, (1_577_836_800, 1_577_836_800))
        if subido:
            (self.dumps / f'{nombre}.uploaded').write_text('marca')
        return ruta

    def marcados(self):
        return [n.removesuffix('.uploaded') for n in self.archivos() if n.endswith('.uploaded')]

    def pendientes(self):
        return [n for n in self.archivos() if n.endswith('.dump') and n not in self.marcados()]

    def subidos(self):
        return [linea.split()[-1].removeprefix(S3) for linea in self.llamadas_aws()]


for _nombre in [n for n in dir(BackupS3BE069Tests) if n.startswith('test_')]:
    setattr(BaseBackup, _nombre, None)
del BackupS3BE069Tests


class ReintentoEnBackupShBE077Tests(BaseBackup):
    VIEJO1, VIEJO2 = 'cf-20261219T083000Z.dump', 'cf-20261220T083000Z.dump'

    def test_be077_falla_y_luego_funciona(self):
        r = self.correr(BACKUP_S3_URI=S3, FAKE_AWS_EXIT='1')
        self.assertEqual(r.returncode, 4)
        self.assertEqual(self.marcados(), [])
        dump = self.pendientes()[0]

        r = self.correr_modo('upload-only', BACKUP_S3_URI=S3)

        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.marcados(), [dump])
        self.assertEqual(self.archivos(), [dump, f'{dump}.uploaded'])  # sin otro pg_dump

    def test_be077_dos_pendientes_suben_junto_al_nuevo_y_no_se_repiten(self):
        self.dump_local(self.VIEJO1)
        self.dump_local(self.VIEJO2)

        r = self.correr(BACKUP_S3_URI=S3)

        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.llamadas_aws()), 3)
        self.assertEqual(self.subidos()[-2:], [self.VIEJO2, self.VIEJO1])  # primero el más nuevo
        self.assertEqual(self.pendientes(), [])
        self.correr_modo('upload-only', BACKUP_S3_URI=S3)
        self.assertEqual(len(self.llamadas_aws()), 3)

    def test_be077_un_fallo_no_corta_los_demas(self):
        self.dump_local(self.VIEJO1)
        self.dump_local(self.VIEJO2)
        self.doble('aws', _AWS_SELECTIVO)

        r = self.correr(BACKUP_S3_URI=S3, FAKE_AWS_FALLA=self.VIEJO2)

        self.assertEqual(r.returncode, 4)
        self.assertEqual(len(self.llamadas_aws()), 3)
        self.assertEqual(self.pendientes(), [self.VIEJO2])

    def test_be077_retencion_borra_la_marca_con_su_dump(self):
        self.dump_local('cf-20200101T000000Z.dump', subido=True, viejo=True)

        r = self.correr(BACKUP_S3_URI=S3)

        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse([n for n in self.archivos() if n.startswith('cf-2020')])
        self.assertNotIn('SIN haber llegado', r.stderr)

    def test_be077_retencion_borra_el_pendiente_vencido_y_avisa(self):
        # Se intenta subir antes de borrar; la retención manda para no llenar el disco.
        self.dump_local('cf-20200101T000000Z.dump', viejo=True)

        r = self.correr(BACKUP_S3_URI=S3, FAKE_AWS_EXIT='1')

        self.assertEqual(r.returncode, 4)
        self.assertIn('cf-20200101T000000Z.dump', ' '.join(self.llamadas_aws()))
        self.assertIn('SIN haber llegado a S3', r.stderr)
        self.assertFalse([n for n in self.archivos() if n.startswith('cf-2020')])

    def test_be077_marca_huerfana_se_borra(self):
        self.dump_local(self.VIEJO1, subido=True).unlink()

        self.correr()

        self.assertNotIn(f'{self.VIEJO1}.uploaded', self.archivos())

    def test_be077_sin_s3_no_sube_ni_marca_ni_avisa(self):
        self.dump_local('cf-20200101T000000Z.dump', viejo=True)

        r = self.correr()

        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.llamadas_aws(), [])
        self.assertEqual(self.marcados(), [])
        self.assertNotIn('S3', r.stdout + r.stderr)

    def test_be077_upload_only_sin_s3_no_hace_nada(self):
        self.dump_local(self.VIEJO1)

        r = self.correr_modo('upload-only')

        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.llamadas_aws(), [])
        self.assertEqual(self.archivos(), [self.VIEJO1])

    def test_be077_restore_check_elige_el_dump_y_no_la_marca(self):
        self.dump_local(self.VIEJO1, subido=True)
        for nombre in ('dropdb', 'createdb'):
            self.doble(nombre, '#!/bin/bash\nexit 0\n')
        self.doble('psql', '#!/bin/bash\n[[ "$*" == *information_schema* ]] && echo 1\nexit 0\n')

        r = subprocess.run(['bash', str(BASE_DIR / 'backup' / 'restore-check.sh')], capture_output=True, text=True,
                           env={'PATH': f"{self.bin}:{os.environ['PATH']}", 'BACKUP_DIR': str(self.dumps)}, timeout=60)

        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f'{self.VIEJO1} -> ', r.stdout)


class ReintentoEnLoopBE077Tests(BaseBackup):
    def correr_loop(self, codigos, **extra):
        self.doble('sleep', _SLEEP)
        self.doble('backup.sh', _BACKUP)
        hora = (datetime.now(ZoneInfo('America/Lima')) + timedelta(hours=12)).strftime('%H:%M')
        env = {'PATH': f"{self.bin}:{os.environ['PATH']}", 'TZ': 'America/Lima', 'BACKUP_DIR': str(self.dumps),
               'BACKUP_TIME': hora, 'FAKE_SLEEP_LOG': str(self.raiz / 'sleep.log'),
               'FAKE_BACKUP_LOG': str(self.raiz / 'backup.log'), 'FAKE_BACKUP_CODIGOS': codigos}
        env.update(extra)
        r = subprocess.run(['bash', str(BASE_DIR / 'backup' / 'loop.sh')], env=env, capture_output=True, text=True,
                           timeout=60)
        esperas = [int(x) for x in (self.raiz / 'sleep.log').read_text().split()]
        llamadas = (self.raiz / 'backup.log').read_text().split()
        return r, [e for e in esperas if e <= 3600], llamadas

    def test_be077_reintenta_con_espera_creciente_sin_otro_dump_hasta_que_sube(self):
        r, esperas, llamadas = self.correr_loop('4 4 0')

        self.assertEqual(llamadas, ['dump', 'upload-only', 'upload-only'])
        self.assertEqual(esperas, [300, 600])

    def test_be077_reintentos_acotados(self):
        r, esperas, llamadas = self.correr_loop('4')

        self.assertEqual(llamadas, ['dump'] + ['upload-only'] * 4)
        self.assertEqual(esperas, [300, 600, 1200, 2400])
        self.assertIn('sin subir', r.stderr)

    def test_be077_no_reintenta_si_la_espera_pasa_del_backup_siguiente(self):
        r, esperas, llamadas = self.correr_loop('4', BACKUP_UPLOAD_RETRY_WAIT='90000')

        self.assertEqual(llamadas, ['dump'])

    def test_be077_dump_fallido_o_correcto_no_reintenta(self):
        for codigos in ('1', '0'):
            with self.subTest(codigo=codigos):
                (self.raiz / 'sleep.log').unlink(missing_ok=True)
                (self.raiz / 'backup.log').unlink(missing_ok=True)
                _, esperas, llamadas = self.correr_loop(codigos)

                self.assertEqual((llamadas, esperas), (['dump'], []))
