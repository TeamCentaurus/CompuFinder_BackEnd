"""BE-075: `product_count` de las listas de taxonomía cuenta solo vigentes (B-04, B-05, B-06), como `products-list`."""
from datetime import timedelta

from django.urls import reverse

from products.models import Brand, Category, Company
from products.tests import LAST_SCRAPE, CatalogV2TestCase

ENDPOINTS = ("category-list", "brand-list", "company-list")


class Be075ProductCountVigentesTests(CatalogV2TestCase):
    def setUp(self):
        super().setUp()
        self.tienda = Company.objects.create(name="Tienda BE075")
        self.otra = Company.objects.create(name="Otra BE075")
        self.marca = Brand.objects.create(name="Marca BE075")
        self.vieja = Brand.objects.create(name="Marca vieja BE075")
        self.cat = Category.objects.create(name="Cat BE075")
        self.cat_vieja = Category.objects.create(name="Cat vieja BE075")
        self.cat_vacia = Category.objects.create(name="Cat vacia BE075")
        self.nuevo("V1", stock=5)
        self.nuevo("V2", stock=0)  # sin stock sí cuenta
        self.nuevo("V3", stock=None, seen=LAST_SCRAPE - timedelta(hours=19))  # dentro de la ventana
        self.nuevo("N1", seen=LAST_SCRAPE - timedelta(hours=21))
        self.nuevo("N2", seen=None)
        self.nuevo("N3", brand=self.vieja, category=self.cat_vieja, seen=LAST_SCRAPE - timedelta(days=3))
        # La vigencia es respecto al último scrape de cada tienda: esta no corre hace 2 días y sigue vigente.
        self.nuevo("O1", company=self.otra, seen=LAST_SCRAPE - timedelta(days=2))

    def nuevo(self, code, *, company=None, brand=None, category=None, **kwargs):
        return self.product(code, company=company or self.tienda, brand=brand or self.marca,
                            category=category or self.cat, **kwargs)

    def conteos(self, endpoint, **params):
        response = self.client.get(reverse(endpoint), params)
        self.assertEqual(response.status_code, 200)
        return [(row["name"], row["product_count"]) for row in response.data]

    def test_be075_cuenta_vigentes_con_o_sin_stock_y_los_demas_salen_en_cero(self):
        categorias = dict(self.conteos("category-list"))
        marcas = dict(self.conteos("brand-list"))
        tiendas = dict(self.conteos("company-list"))

        self.assertEqual((categorias["Cat BE075"], categorias["Cat vieja BE075"], categorias["Cat vacia BE075"]),
                         (4, 0, 0))
        self.assertEqual((marcas["Marca BE075"], marcas["Marca vieja BE075"]), (4, 0))
        self.assertEqual((tiendas["Tienda BE075"], tiendas["Otra BE075"]), (3, 1))

    def test_be075_coincide_con_el_total_de_products_list(self):
        for param, endpoint, obj in (("category", "category-list", self.cat), ("brand", "brand-list", self.marca)):
            with self.subTest(endpoint=endpoint):
                obj.refresh_from_db()  # el slug lo pone un trigger de la base
                self.assertEqual(self.list(**{param: obj.slug}).data["count"], dict(self.conteos(endpoint))[obj.name])

    def test_be075_orden_por_product_count_usa_el_conteo_nuevo(self):
        # Con todos los productos, "Cat vieja" (1) iría antes que "Cat vacia" (0); con vigentes empatan en 0.
        for code in ("N4", "N5", "N6", "N7", "N8", "N9"):
            self.nuevo(code, brand=self.vieja, category=self.cat_vieja, seen=LAST_SCRAPE - timedelta(days=3))
        nombres = [n for n, _ in self.conteos("category-list", ordering="-product_count")]

        self.assertEqual(nombres[0], "Cat BE075")

    def test_be075_una_sola_consulta_ademas_de_la_api_key(self):
        for endpoint in ENDPOINTS:
            with self.subTest(endpoint=endpoint), self.assertNumQueries(2):
                self.client.get(reverse(endpoint))
