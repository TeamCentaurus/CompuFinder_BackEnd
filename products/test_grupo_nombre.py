"""BE-073: nombre del producto homologado (spec homologacion-productos D7, tarea 2b)."""
from django.contrib.auth.models import User
from django.db import connection
from django.urls import reverse

from products.models import ProductGroup
from products.tests import ProductoAgrupadoTestCase


class Be073NombreGrupoTests(ProductoAgrupadoTestCase):
    def columna(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT data_type, character_maximum_length, is_nullable, column_default FROM information_schema.columns "
                "WHERE table_name = 'products_productgroup' AND column_name = 'name'")
            return cursor.fetchone()

    def test_d7_columna_varchar_200_null_sin_default(self):
        self.assertEqual(self.columna(), ("character varying", 200, "YES", None))

    def test_d7_insert_con_sql_sin_nombre_queda_null(self):
        with connection.cursor() as cursor:  # el scraper escribe con SQL (ADR 0006)
            cursor.execute(
                "INSERT INTO products_productgroup (brand_id, category_id, created_at) VALUES (%s, %s, now()) "
                "RETURNING id", [self.wd.pk, self.ssd.pk])
            pk = cursor.fetchone()[0]

        self.assertIsNone(ProductGroup.objects.get(pk=pk).name)

    def entrar_al_admin(self):
        self.client.force_login(User.objects.create_superuser("admin073", "a@a.a", "x"))

    def guardar(self, group, name):
        prefix = "products"
        return self.client.post(reverse("admin:products_productgroup_change", args=[group.pk]), {
            "name": name, "mpn": "", "brand": self.wd.pk, "category": self.ssd.pk,
            f"{prefix}-TOTAL_FORMS": "0", f"{prefix}-INITIAL_FORMS": "0",
        })

    def test_d7_el_admin_edita_el_nombre_y_vacio_queda_null(self):
        self.entrar_al_admin()
        group = ProductGroup.objects.create(brand=self.wd, category=self.ssd)

        self.assertEqual(self.guardar(group, "WD Black SN850X 1TB").status_code, 302)
        group.refresh_from_db()
        self.assertEqual(group.name, "WD Black SN850X 1TB")

        self.assertEqual(self.guardar(group, "").status_code, 302)
        group.refresh_from_db()
        self.assertIsNone(group.name)

    def test_d7_el_admin_muestra_y_busca_por_nombre(self):
        self.entrar_al_admin()
        ProductGroup.objects.create(brand=self.wd, category=self.ssd, name="Nombre Buscable 9")

        response = self.client.get(reverse("admin:products_productgroup_changelist"), {"q": "buscable"})

        self.assertContains(response, "Nombre Buscable 9")
