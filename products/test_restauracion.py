"""BE-076: el dump se tiene que poder restaurar (spec despliegue-beta E6).

`pg_restore` corre con `search_path` vacío; al recrear el índice trigram llama a `products_unaccent`, así que la
función no puede depender del `search_path`.
"""
from django.db import connection, transaction
from django.test import TestCase


class Be076UnaccentSinSearchPathTests(TestCase):
    def consultar_sin_search_path(self, sql):
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL search_path = ''")
                cursor.execute(sql)
                fila = cursor.fetchone()
            transaction.set_rollback(True)  # deshace el SET LOCAL
        return fila[0]

    def test_be076_products_unaccent_funciona_con_search_path_vacio(self):
        resultado = self.consultar_sin_search_path("SELECT public.products_unaccent('Cámara Ñandú 4K')")

        self.assertEqual(resultado, "Camara Nandu 4K")

    def test_be076_sigue_siendo_immutable_estricta_y_parallel_safe(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT provolatile, proisstrict, proparallel FROM pg_proc "
                "WHERE oid = 'public.products_unaccent(text)'::regprocedure")

            self.assertEqual(cursor.fetchone(), ("i", True, "s"))
