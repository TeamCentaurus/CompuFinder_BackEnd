from datetime import date, datetime, timezone
from decimal import Decimal
from django.utils.timezone import now as timezone_now

from django.conf import settings
from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework.test import APITestCase

from products.models import ApiKey, Brand, Category, Company, Price, Product, Stock


class StockListBE005Tests(APITestCase):
    """BE-005: `stock/?code=` devolvía filas de `products_price` en vez de `products_stock`."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="tester", password="x")
        company = Company.objects.create(name="Tienda A")
        brand = Brand.objects.create(name="Asus")
        category = Category.objects.create(name="Laptops")
        common = dict(company=company, brand=brand, category=category,
                      price_usd=Decimal("100.00"), price_pen=Decimal("370.00"))
        cls.product = Product.objects.create(code="P1", name="Laptop 1", **common)
        cls.other = Product.objects.create(code="P2", name="Laptop 2", **common)

        cls.t1 = datetime(2025, 1, 1, 6, 0, tzinfo=timezone.utc)
        cls.t2 = datetime(2025, 1, 2, 6, 0, tzinfo=timezone.utc)
        # Insertados en desorden para comprobar el orden por fecha
        Stock.objects.create(code=cls.product, stock=3, datetime_scraper=cls.t2)
        Stock.objects.create(code=cls.product, stock=7, datetime_scraper=cls.t1)
        Stock.objects.create(code=cls.other, stock=99, datetime_scraper=cls.t1)
        # Precio del mismo producto: no debe aparecer en la respuesta de stock
        Price.objects.create(code=cls.product, price_usd=Decimal("100.00"),
                             price_pen=Decimal("370.00"), datetime_scraper=cls.t1)

    def setUp(self):
        self.client.force_authenticate(user=self.user)
        self.url = reverse("stock-list")

    def test_be005_devuelve_filas_de_stock_del_producto_en_orden(self):
        response = self.client.get(self.url, {"code": "P1"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [(row["code"], row["stock"]) for row in response.data],
            [("P1", 7), ("P1", 3)],
        )
        self.assertEqual(set(response.data[0]), {"code", "stock", "datetime_scraper"})

    def test_be005_producto_con_precios_pero_sin_stock_da_404(self):
        Price.objects.create(code=self.other, price_usd=Decimal("1.00"),
                             price_pen=Decimal("3.70"), datetime_scraper=self.t1)
        Stock.objects.filter(code=self.other).delete()

        response = self.client.get(self.url, {"code": "P2"})

        self.assertEqual(response.status_code, 404)

    def test_be005_sin_code_da_404(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)


# ---------------------------------------------------------------------------------------------------------------
# Spec specs/catalogo-acceso-y-taxonomia.md (BE-010 a BE-013)
# ---------------------------------------------------------------------------------------------------------------

from django.core.cache import cache
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


OFFER_STATS_FIELDS = [
    "stats_currency", "price_min_90d_usd", "price_max_90d_usd", "price_avg_90d_usd", "price_min_90d_pen",
    "price_max_90d_pen", "price_avg_90d_pen", "price_days_90d", "price_change_1d_usd", "price_change_1d_pen",
    "price_change_1d_pct", "price_last_changed_at", "at_min_90d",
]


def make_product(code, company, brand, category):
    return Product.objects.create(
        code=code, name=f"Producto {code}", company=company, brand=brand, category=category,
        price_usd=Decimal("100.00"), price_pen=Decimal("370.00"), datetime_scraper=timezone_now(),
    )


def insert_like_airflow(table, name):
    """Inserta como el DAG: SQL crudo con solo `name` (sin pasar por el ORM)."""
    with connection.cursor() as cursor:
        cursor.execute(f"INSERT INTO {table} (name) VALUES (%s) RETURNING slug", [name])
        return cursor.fetchone()[0]


class PublicCatalogTestCase(APITestCase):
    def setUp(self):
        cache.clear()  # el throttling guarda contadores en la caché; cada test empieza de cero
        # api-keys D2: todo pedido a /api/v1/ necesita clave; los tests usan una `first-party` creada por test.
        self.api_key_obj, self.api_key = ApiKey.objects.create_key(name="tests", tier="first-party",
                                                               last_used_at=timezone_now())
        self.client.credentials(HTTP_X_API_KEY=self.api_key)


class AccesoPublicoTests(PublicCatalogTestCase):
    """R1, R2 (BE-010)."""

    @classmethod
    def setUpTestData(cls):
        company = Company.objects.create(name="Tienda A")
        brand = Brand.objects.create(name="Asus")
        category = Category.objects.create(name="Laptops")
        make_product("P1", company, brand, category)

    def test_e1_category_list_sin_token_responde_200(self):
        response = self.client.get(reverse("category-list"))

        self.assertEqual(response.status_code, 200)

    def test_e2_product_detail_sin_token_200_y_404_si_no_existe(self):
        ok = self.client.get(reverse("product-detail", args=["P1"]))
        missing = self.client.get(reverse("product-detail", args=["NO-EXISTE"]))

        self.assertEqual(ok.status_code, 200)
        self.assertEqual(missing.status_code, 404)

    def test_e3_token_invalido_no_da_401(self):  # B2: el Bearer se ignora; manda la API key
        self.client.credentials(HTTP_X_API_KEY=self.api_key, HTTP_AUTHORIZATION="Bearer token-invalido")
        self.client.cookies["access_token"] = "token-vencido"

        for name, kwargs in [
            ("product-list", {}),
            ("product-discount", {}),
            ("product-name", {}),
            ("product-detail", {"args": ["P1"]}),
            ("company-list", {}),
            ("brand-list", {}),
            ("category-list", {}),
            ("scrape-status", {}),
        ]:
            with self.subTest(endpoint=name):
                response = self.client.get(reverse(name, **kwargs))
                self.assertEqual(response.status_code, 200)

    def test_e3_prices_y_stock_con_token_invalido_no_dan_401(self):
        Price.objects.create(code_id="P1", price_usd=Decimal("1.00"), price_pen=Decimal("3.70"))
        Stock.objects.create(code_id="P1", stock=1)
        self.client.credentials(HTTP_X_API_KEY=self.api_key, HTTP_AUTHORIZATION="Bearer token-invalido")

        for name in ("price-list", "stock-list"):
            with self.subTest(endpoint=name):
                response = self.client.get(reverse(name), {"code": "P1"})
                self.assertEqual(response.status_code, 200)



class TaxonomiaListasTests(PublicCatalogTestCase):
    """R7, R8 (BE-012)."""

    @classmethod
    def setUpTestData(cls):
        company = Company.objects.create(name="Tienda A")
        brand = Brand.objects.create(name="Asus")
        laptops = Category.objects.create(name="Laptops")
        Category.objects.create(name="Tarjetas de video")
        for code in ("L1", "L2", "L3"):
            make_product(code, company, brand, laptops)

    def test_e4_category_list_con_slug_y_product_count(self):
        response = self.client.get(reverse("category-list"), {"ordering": "name"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [dict(row) for row in response.data],
            [
                {"id": Category.objects.get(name="Laptops").id, "name": "Laptops", "slug": "laptops",
                 "product_count": 3},
                {"id": Category.objects.get(name="Tarjetas de video").id, "name": "Tarjetas de video",
                 "slug": "tarjetas-de-video", "product_count": 0},
            ],
        )

    def test_e4_brand_y_company_list_tienen_la_misma_forma(self):
        for name, expected in [
            ("brand-list", {"name": "Asus", "slug": "asus", "product_count": 3}),
            ("company-list", {"name": "Tienda A", "slug": "tienda-a", "product_count": 3}),
        ]:
            with self.subTest(endpoint=name):
                row = dict(self.client.get(reverse(name)).data[0])
                # moneda-usd: solo la tienda trae su moneda base (B-06)
                extra = {"price_base_currency"} if name == "company-list" else set()
                self.assertEqual(set(row), {"id", "name", "slug", "product_count"} | extra)
                self.assertEqual({k: row[k] for k in expected}, expected)

    def test_e5_ordering_por_product_count_descendente(self):
        response = self.client.get(reverse("category-list"), {"ordering": "-product_count"})

        self.assertEqual([row["name"] for row in response.data], ["Laptops", "Tarjetas de video"])

    def test_b3_ordering_no_permitido_usa_el_orden_por_defecto(self):
        Category.objects.create(name="Accesorios")

        response = self.client.get(reverse("category-list"), {"ordering": "id"})

        self.assertEqual(
            [row["name"] for row in response.data], ["Accesorios", "Laptops", "Tarjetas de video"]
        )

    def test_e10_numero_de_consultas_constante(self):
        for i in range(10):
            Category.objects.create(name=f"Categoria {i}")
        url = reverse("category-list")

        with self.assertNumQueries(2):  # clave + lista
            response = self.client.get(url)

        self.assertEqual(len(response.data), 12)


class SlugTriggerTests(APITestCase):
    """R3–R6 (BE-011): el trigger completa el slug de lo que inserta Airflow por SQL."""

    def test_e6_insert_por_sql_genera_slug(self):
        self.assertEqual(insert_like_airflow("products_brand", "Cooler Master"), "cooler-master")

    def test_e7_choque_de_slug_agrega_sufijo(self):
        Brand.objects.create(name="ASUS")  # slug "asus"

        self.assertEqual(insert_like_airflow("products_brand", "Asus"), "asus-2")
        self.assertEqual(insert_like_airflow("products_brand", "asus"), "asus-3")

    def test_r3_tildes_simbolos_y_guiones(self):
        cases = {
            "Tarjetas de Video": "tarjetas-de-video",
            "Teclados & Mouse": "teclados-mouse",
            "Cámaras Web": "camaras-web",
            "  Pingüino -- Ñandú  ": "pinguino-nandu",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(insert_like_airflow("products_category", name), expected)

    def test_r6_renombrar_no_cambia_el_slug(self):
        insert_like_airflow("products_company", "Tienda A")
        with connection.cursor() as cursor:
            cursor.execute("UPDATE products_company SET name = 'Tienda A Perú' WHERE name = 'Tienda A'")

        self.assertEqual(Company.objects.get(name="Tienda A Perú").slug, "tienda-a")

    def test_b1_nombre_sin_caracteres_validos_da_sin_nombre(self):
        self.assertEqual(insert_like_airflow("products_brand", "®™"), "sin-nombre")
        self.assertEqual(insert_like_airflow("products_brand", "©"), "sin-nombre-2")

    def test_b2_nombre_largo_con_tildes_cabe_en_120(self):
        name = ("Ñandú Cámara " * 8)[:100]
        first = insert_like_airflow("products_category", name)
        second = insert_like_airflow("products_category", name.upper())  # otro name, mismo slug

        self.assertLessEqual(len(first), 120)
        self.assertTrue(first.startswith("nandu-camara-nandu"))
        self.assertEqual(second, f"{first}-2")


class ScrapeStatusTests(PublicCatalogTestCase):
    """R9 (BE-013)."""

    def test_e9_devuelve_el_datetime_scraper_mas_reciente_en_utc(self):
        company = Company.objects.create(name="Tienda A")
        brand = Brand.objects.create(name="Asus")
        category = Category.objects.create(name="Laptops")
        product = make_product("P1", company, brand, category)
        for moment in (datetime(2026, 12, 9, 23, 40, tzinfo=timezone.utc),
                       datetime(2026, 12, 10, 23, 41, tzinfo=timezone.utc)):
            Price.objects.create(code=product, price_usd=Decimal("1.00"), price_pen=Decimal("3.70"),
                                 datetime_scraper=moment)

        response = self.client.get(reverse("scrape-status"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"finished_at": "2026-12-10T23:41:00Z"})

    def test_b4_sin_precios_devuelve_null(self):
        response = self.client.get(reverse("scrape-status"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"finished_at": None})


class SlugMigrationTests(TransactionTestCase):
    """R4 y B6: backfill de la migración 0003 y migración hacia atrás."""

    before = [("products", "0002_taxonomia_slug")]
    after = [("products", "0003_slug_trigger_y_backfill")]

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())  # dejar la base en la última migración

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def column_exists(self, table, column):
        with connection.cursor() as cursor:
            return column in [c.name for c in connection.introspection.get_table_description(cursor, table)]

    def test_e8_backfill_de_filas_existentes(self):
        old_apps = self.migrate(self.before)  # columna slug existe, todavía sin trigger
        OldCategory = old_apps.get_model("products", "Category")
        camaras = OldCategory.objects.create(name="Cámaras Web")
        teclados = OldCategory.objects.create(name="Teclados & Mouse")
        repetida = OldCategory.objects.create(name="CAMARAS WEB")
        self.assertIsNone(OldCategory.objects.get(pk=camaras.pk).slug)

        self.migrate(self.after)

        with connection.cursor() as cursor:
            cursor.execute("SELECT id, slug FROM products_category")
            slugs = dict(cursor.fetchall())
        self.assertEqual(slugs[camaras.pk], "camaras-web")
        self.assertEqual(slugs[teclados.pk], "teclados-mouse")
        self.assertEqual(slugs[repetida.pk], "camaras-web-2")  # sufijo en orden de id (R4)

    def test_b6_migracion_hacia_atras_quita_trigger_y_columna(self):
        self.migrate([("products", "0001_initial")])

        self.assertFalse(self.column_exists("products_brand", "slug"))
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM pg_trigger WHERE tgname LIKE 'products_%_set_slug'")
            self.assertEqual(cursor.fetchone()[0], 0)
            cursor.execute("SELECT count(*) FROM pg_proc WHERE proname IN ('products_slugify', 'products_set_slug')")
            self.assertEqual(cursor.fetchone()[0], 0)
            # Sin trigger, el INSERT de Airflow sigue funcionando
            cursor.execute("INSERT INTO products_brand (name) VALUES ('Asus')")


# ---------------------------------------------------------------------------------------------------------------
# Spec specs/products-list-v2.md (BE-020, BE-030–BE-035)
# ---------------------------------------------------------------------------------------------------------------

from io import StringIO

from django.core.management import CommandError, call_command

LAST_SCRAPE = datetime(2025, 1, 20, 5, 0, tzinfo=timezone.utc)  # 00:00 en Lima


class CatalogV2TestCase(PublicCatalogTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.store_a = Company.objects.create(name="Tienda A")
        cls.store_b = Company.objects.create(name="Tienda B")
        cls.asus = Brand.objects.create(name="ASUS")
        cls.msi = Brand.objects.create(name="MSI")
        cls.gigabyte = Brand.objects.create(name="Gigabyte")
        cls.gpu = Category.objects.create(name="Tarjeta de Video")
        cls.monitors = Category.objects.create(name="Monitores")

    @classmethod
    def product(cls, code, price="100.00", *, company=None, brand=None, category=None, stock=5,
                seen=LAST_SCRAPE, name=None, discount=None, discount_status=False, image="https://img/x.jpg",
                link="https://tienda/x"):
        return Product.objects.create(
            code=code, name=name or f"Producto {code}", company=company or cls.store_a,
            brand=brand or cls.asus, category=category or cls.gpu, price_pen=Decimal(price),
            price_usd=(Decimal(price) / Decimal("3.8")).quantize(Decimal("0.01")), stock=stock,
            datetime_scraper=seen, discount=None if discount is None else Decimal(discount),
            discount_status=discount_status, image=image, link=link,
        )

    def list(self, **params):
        return self.client.get(reverse("product-list"), params)

    def codes(self, response):
        self.assertEqual(response.status_code, 200, response.content)
        return [item["code"] for item in response.data["results"]]


class ProductsListV2Tests(CatalogV2TestCase):
    def test_e1_precios_como_texto_decimal(self):
        self.product("P1", "3066.11")

        item = self.list().data["results"][0]

        self.assertEqual(item["price_pen"], "3066.11")
        self.assertIsInstance(item["price_usd"], str)

    def test_e2_filtro_por_slug_de_categoria_y_objeto_name_slug(self):
        self.product("GPU", category=self.gpu)
        self.product("MON", category=self.monitors)

        response = self.list(category="tarjeta-de-video")

        self.assertEqual(self.codes(response), ["GPU"])
        item = response.data["results"][0]
        self.assertEqual(item["category"], {"name": "Tarjeta de Video", "slug": "tarjeta-de-video"})
        self.assertEqual(item["brand"], {"name": "ASUS", "slug": "asus"})
        self.assertEqual(item["company"], {"name": "Tienda A", "slug": "tienda-a", "price_base_currency": "USD"})

    def test_e3_varias_marcas_separadas_por_coma(self):
        self.product("A", brand=self.asus)
        self.product("M", brand=self.msi)
        self.product("G", brand=self.gigabyte)

        self.assertEqual(sorted(self.codes(self.list(brand="asus,msi"))), ["A", "M"])

    def test_e4_rango_de_precio_inclusivo(self):
        for code, price in [("P1", "999.99"), ("P2", "1000.00"), ("P3", "3000.00"), ("P4", "3000.01")]:
            self.product(code, price)

        response = self.list(price_pen__gte="1000", price_pen__lte="3000")

        self.assertEqual(self.codes(response), ["P2", "P3"])

    def test_e5_in_stock(self):
        self.product("SIN", stock=0)
        self.product("CON", stock=5)

        response = self.list(in_stock="true")

        self.assertEqual(self.codes(response), ["CON"])
        self.assertTrue(response.data["results"][0]["in_stock"])
        self.assertEqual(self.codes(self.list(in_stock="false")), ["SIN"])

    def test_e6_has_discount_y_discount_pct(self):
        self.product("DESC", discount="-0.14", discount_status=True)
        self.product("NORMAL")

        response = self.list(has_discount="true")

        self.assertEqual(self.codes(response), ["DESC"])
        self.assertEqual(response.data["results"][0]["discount_pct"], 14)
        self.assertEqual(self.codes(self.list(has_discount="false")), ["NORMAL"])

    def test_e7_busqueda_todas_las_palabras(self):
        self.product("GPU", name="Tarjeta De Video Asus Rtx 4070 Rog Strix Gaming 12gb", brand=self.asus)
        self.product("MON", name="Monitor Lg 24 Pulgadas", brand=self.msi)

        self.assertEqual(self.codes(self.list(search="rtx 4070 asus")), ["GPU"])

    def test_e8_busqueda_en_la_marca(self):
        samsung = Brand.objects.create(name="SAMSUNG")
        self.product("S1", name="Monitor 27 pulgadas IPS", brand=samsung)
        self.product("X1", name="Monitor 24 pulgadas")

        self.assertEqual(self.codes(self.list(search="samsung")), ["S1"])

    def test_e9_relevancia_sin_ordering(self):
        self.product("LEJANO", "10.00", name="Brazo articulado para monitor de escritorio compatible con LG y otras")
        self.product("CERCANO", "900.00", name="Monitor LG")

        self.assertEqual(self.codes(self.list(search="monitor lg")), ["CERCANO", "LEJANO"])

    def test_e9b_busqueda_sin_tildes(self):
        self.product("R1", name="Refrigeración líquida 240mm")

        self.assertEqual(self.codes(self.list(search="REFRIGERACION liquida")), ["R1"])

    def test_e10_exclude(self):
        for code in ("P1", "P2", "P3"):
            self.product(code)

        self.assertEqual(self.codes(self.list(category="tarjeta-de-video", exclude="P1")), ["P2", "P3"])

    def test_e11_limit_por_defecto_24_y_maximo_100(self):
        Product.objects.bulk_create([
            Product(code=f"B{i:03d}", name="x", company=self.store_a, brand=self.asus, category=self.gpu,
                    price_pen=Decimal("1.00"), price_usd=Decimal("1.00"), stock=1, datetime_scraper=LAST_SCRAPE)
            for i in range(105)
        ])

        default = self.list()
        capped = self.list(limit=500)

        self.assertEqual(len(default.data["results"]), 24)
        self.assertEqual(default.data["count"], 105)
        self.assertEqual(len(capped.data["results"]), 100)

    def test_e12_no_vigentes_fuera_salvo_include_stale(self):
        self.product("VIGENTE")
        self.product("VIEJO", seen=datetime(2025, 1, 10, 5, 0, tzinfo=timezone.utc))

        self.assertEqual(self.codes(self.list()), ["VIGENTE"])
        stale = self.list(include_stale="true")
        old = next(item for item in stale.data["results"] if item["code"] == "VIEJO")
        self.assertFalse(old["is_current"])
        self.assertFalse(old["in_stock"])

    def test_e12b_vigencia_es_por_tienda(self):
        # Tienda B scrapeó por última vez el día 10: sus productos de ese día siguen vigentes (R3, por tienda).
        self.product("A1")
        self.product("B1", company=self.store_b, seen=datetime(2025, 1, 10, 5, 0, tzinfo=timezone.utc))

        self.assertEqual(self.codes(self.list()), ["A1", "B1"])

    def test_e13_detalle_de_no_vigente(self):
        self.product("VIGENTE")
        self.product("VIEJO", seen=datetime(2025, 1, 10, 5, 0, tzinfo=timezone.utc))

        response = self.client.get(reverse("product-detail", args=["VIEJO"]))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_current"])

    def test_e14_orden_por_descuento(self):
        self.product("D30", discount="-0.30", discount_status=True)
        self.product("NADA")
        self.product("D10", discount="-0.10", discount_status=True)

        self.assertEqual(self.codes(self.list(ordering="-discount")), ["D30", "D10", "NADA"])

    def test_e15_desempate_por_code(self):
        self.product("Z", "50.00")
        self.product("A", "50.00")

        self.assertEqual(self.codes(self.list(ordering="price_pen")), ["A", "Z"])
        self.assertEqual(self.codes(self.list(ordering="-price_pen")), ["A", "Z"])

    def test_b1_slug_inexistente_da_count_0(self):
        self.product("P1")

        response = self.list(category="no-existe")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_b2_precio_invalido_da_400(self):
        self.assertEqual(self.list(price_pen__gte="abc").status_code, 400)

    def test_b3_busqueda_de_1_caracter_400_y_vacia_se_ignora(self):
        self.product("P1")

        self.assertEqual(self.list(search="a").status_code, 400)
        self.assertEqual(self.codes(self.list(search="")), ["P1"])

    def test_b4_ordering_no_permitido_usa_el_orden_por_defecto(self):
        self.product("CARO", "200.00")
        self.product("BARATO", "100.00")

        self.assertEqual(self.codes(self.list(ordering="stock")), ["BARATO", "CARO"])

    def test_b5_sin_imagen_ni_link(self):
        self.product("P1", image=None, link=None)

        item = self.list().data["results"][0]

        self.assertIsNone(item["image_url"])
        self.assertIsNone(item["offer_url"])

    def test_b6_descuento_activo_sin_valor(self):
        self.product("P1", discount=None, discount_status=True)

        self.assertIsNone(self.list().data["results"][0]["discount_pct"])

    def test_b7_tienda_sin_productos_no_afecta_la_vigencia(self):
        Company.objects.create(name="Tienda Nueva")
        self.product("P1")

        self.assertEqual(self.codes(self.list()), ["P1"])

    def test_b8_booleano_invalido_da_400(self):
        self.assertEqual(self.list(in_stock="talvez").status_code, 400)
        self.assertEqual(self.list(has_discount="talvez").status_code, 400)


# ---------------------------------------------------------------------------------------------------------------
# Spec specs/estadisticas-precio.md (BE-021, BE-022, BE-026, BE-033)
# ---------------------------------------------------------------------------------------------------------------

def lima(day, hour=5, minute=0, month=1, year=2025):
    """Instante en UTC a partir de una hora de Lima (UTC−5)."""
    from zoneinfo import ZoneInfo
    return datetime(year, month, day, hour, minute, tzinfo=ZoneInfo("America/Lima")).astimezone(timezone.utc)


class PriceStatsTestCase(CatalogV2TestCase):
    """Moneda principal US$ (enmienda §9b): en estos tests el precio que se pasa es el de US$; S/ = US$ × 3,8."""

    @classmethod
    def product(cls, code, price="100.00", **kwargs):
        product = super().product(code, price, **kwargs)
        Product.objects.filter(code=code).update(price_usd=Decimal(price), price_pen=Decimal(price) * Decimal("3.8"))
        product.refresh_from_db()
        return product

    def prices(self, product, *pairs):
        """pairs: (instante, precio en US$)."""
        for moment, price in pairs:
            Price.objects.create(code=product, price_usd=Decimal(price), price_pen=Decimal(price) * Decimal("3.8"),
                                 datetime_scraper=moment)

    def refresh(self):
        call_command("refrescar_estadisticas", stdout=StringIO())

    def detail(self, code):
        response = self.client.get(reverse("product-detail", args=[code]))
        self.assertEqual(response.status_code, 200)
        return response.data


class EstadisticasPrecioTests(PriceStatsTestCase):
    def test_e1_min_max_avg_y_dias(self):
        p = self.product("P1", "110.00")
        self.prices(p, (lima(17), "100"), (lima(18), "90"), (lima(19), "120"), (lima(20), "110"))
        self.refresh()

        data = self.detail("P1")

        self.assertEqual(data["price_min_90d_usd"], "90.00")
        self.assertEqual(data["price_max_90d_usd"], "120.00")
        self.assertEqual(data["price_avg_90d_usd"], "105.00")
        self.assertEqual(data["price_days_90d"], 4)

    def test_e2_ventana_de_90_dias_y_first_seen(self):
        p = self.product("P1", "110.00")
        hace_100 = lima(12, month=10, year=2024)  # 2025-01-20 menos 100 días
        self.prices(p, (hace_100, "50"), (lima(19), "100"), (lima(20), "110"))
        self.refresh()

        data = self.detail("P1")

        self.assertEqual(data["price_min_90d_usd"], "100.00")
        self.assertEqual(data["price_days_90d"], 2)
        self.assertEqual(data["first_seen_at"], hace_100.isoformat().replace("+00:00", "Z"))

    def test_e3_varias_filas_el_mismo_dia_vale_la_ultima(self):
        p = self.product("P1", "95.00")
        self.prices(p, (lima(20, 0, 5), "100"), (lima(20, 0, 30), "95"))
        self.refresh()

        data = self.detail("P1")

        self.assertEqual((data["price_min_90d_usd"], data["price_max_90d_usd"], data["price_days_90d"]), ("95.00", "95.00", 1))

    def test_e4_cambio_vs_ayer(self):
        p = self.product("P1", "3066.11")
        self.prices(p, (lima(19), "3186.11"), (lima(20), "3066.11"))
        self.refresh()

        self.assertEqual(self.detail("P1")["price_change_1d_usd"], "-120.00")

    def test_e5_sin_dia_anterior_el_cambio_es_null(self):
        p = self.product("P1")
        self.prices(p, (lima(18), "120"), (lima(20), "100"))
        self.refresh()

        self.assertIsNone(self.detail("P1")["price_change_1d_usd"])

    def test_e6_orden_por_mayor_baja(self):
        for code, before, now in [("SUBE", "100", "120"), ("BAJA300", "1300", "1000"), ("BAJA50", "550", "500")]:
            p = self.product(code, now)
            self.prices(p, (lima(19), before), (lima(20), now))
        self.prices(self.product("SINDATO", "10"), (lima(20), "10"))
        self.refresh()

        codes = self.codes(self.list(ordering="-price_drop"))

        self.assertEqual(codes[:2], ["BAJA300", "BAJA50"])
        self.assertEqual(set(codes[2:]), {"SUBE", "SINDATO"})

    def test_e7_orden_por_recientes(self):
        viejo = self.product("VIEJO")
        nuevo = self.product("NUEVO")
        self.prices(viejo, (lima(28, month=10, year=2024), "100"), (lima(20), "100"))
        self.prices(nuevo, (lima(10), "100"), (lima(20), "100"))
        self.refresh()

        self.assertEqual(self.codes(self.list(ordering="-created_at")), ["NUEVO", "VIEJO"])

    def test_e10_producto_sin_refrescar_tiene_estadisticas_null(self):
        self.product("NUEVO")

        data = self.detail("NUEVO")

        for field in ("price_min_90d_usd", "price_max_90d_usd", "price_avg_90d_usd", "price_days_90d", "price_change_1d_usd",
                      "first_seen_at"):
            self.assertIsNone(data[field], field)

    def test_e11_lista_sin_n_mas_1(self):
        for i in range(5):
            p = self.product(f"P{i}")
            self.prices(p, (lima(19), "100"), (lima(20), "90"))
        self.refresh()

        with self.assertNumQueries(3):  # clave + count + página
            response = self.list()

        self.assertEqual(len(response.data["results"]), 5)
        self.assertEqual(response.data["results"][0]["price_change_1d_usd"], "-10.00")

    def test_r6_no_vigente_sin_cambio_vs_ayer(self):
        self.product("VIGENTE")
        p = self.product("VIEJO", seen=lima(11))
        self.prices(p, (lima(10), "120"), (lima(11), "100"))
        self.refresh()

        data = self.detail("VIEJO")

        self.assertIsNone(data["price_change_1d_usd"])
        self.assertEqual(data["price_min_90d_usd"], "100.00")

    def test_b2_un_solo_dia_de_historial(self):
        p = self.product("P1", "80.00")
        self.prices(p, (lima(20), "80"))
        self.refresh()

        data = self.detail("P1")

        self.assertEqual((data["price_min_90d_usd"], data["price_max_90d_usd"], data["price_avg_90d_usd"]),
                         ("80.00", "80.00", "80.00"))
        self.assertEqual(data["price_days_90d"], 1)
        self.assertIsNone(data["price_change_1d_usd"])

    def test_b6_base_sin_precios(self):
        self.product("P1")
        self.refresh()

        response = self.list()

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["results"][0]["price_min_90d_usd"])

    def test_b7_refrescar_dos_veces(self):
        p = self.product("P1")
        self.prices(p, (lima(20), "80"))

        self.refresh()
        self.refresh()

        self.assertEqual(self.detail("P1")["price_min_90d_usd"], "80.00")


class PricesRangoTests(PriceStatsTestCase):
    def setUp(self):
        super().setUp()
        self.p = self.product("P1")
        self.url = reverse("price-list")

    def test_e8_rango_inclusivo_un_punto_por_dia(self):
        self.prices(self.p, (lima(31, month=10, year=2024), "100"), (lima(1, month=11, year=2024), "101"),
                    (lima(2, month=11, year=2024), "102"))

        response = self.client.get(self.url, {"code": "P1", "desde": "2024-11-01", "hasta": "2024-11-02"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual([(row["date"], row["price_usd"]) for row in response.data],
                         [("2024-11-01", "101.00"), ("2024-11-02", "102.00")])
        self.assertEqual(set(response.data[0]), {"date", "price_pen", "price_usd", "price_usd_source", "fx_rate", "discount"})

    def test_e8b_sin_fechas_todo_el_historial_y_un_punto_por_dia(self):
        self.prices(self.p, (lima(19), "100"), (lima(20, 0, 5), "99"), (lima(20, 0, 30), "98"))

        response = self.client.get(self.url, {"code": "P1"})

        self.assertEqual([(row["date"], row["price_usd"]) for row in response.data],
                         [("2025-01-19", "100.00"), ("2025-01-20", "98.00")])

    def test_e9_sin_precios_en_el_rango_da_lista_vacia(self):
        self.prices(self.p, (lima(20), "100"))

        response = self.client.get(self.url, {"code": "P1", "desde": "2024-01-01", "hasta": "2024-01-31"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_r11_producto_inexistente_da_404(self):
        self.assertEqual(self.client.get(self.url, {"code": "NO-EXISTE"}).status_code, 404)

    def test_b1_dia_en_hora_de_lima(self):
        self.prices(self.p, (lima(19, 23, 30), "100"))  # 04:30 UTC del día 20

        response = self.client.get(self.url, {"code": "P1"})

        self.assertEqual(response.data[0]["date"], "2025-01-19")

    def test_b3_fecha_invalida_da_400(self):
        self.assertEqual(self.client.get(self.url, {"code": "P1", "desde": "2025-13-01"}).status_code, 400)

    def test_b4_desde_posterior_a_hasta_da_400(self):
        response = self.client.get(self.url, {"code": "P1", "desde": "2025-01-20", "hasta": "2025-01-01"})

        self.assertEqual(response.status_code, 400)

    def test_b5_sin_code_da_400(self):
        self.assertEqual(self.client.get(self.url).status_code, 400)


# ---------------------------------------------------------------------------------------------------------------
# Spec specs/producto-agrupado.md (BE-023, BE-024)
# ---------------------------------------------------------------------------------------------------------------

from products.grouping import extract_mpn
from products.models import OfferClick, ProductGroup


class ProductoAgrupadoTestCase(CatalogV2TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.cyc = Company.objects.create(name="Cyccomputer")
        cls.imp = Company.objects.create(name="Impacto")
        cls.serco = Company.objects.create(name="Sercoplus")
        cls.wd = Brand.objects.create(name="Western Digital")
        cls.samsung = Brand.objects.create(name="Samsung")
        cls.ssd = Category.objects.create(name="Almacenamiento")

    def agrupar(self, *args):
        out = StringIO()
        call_command("agrupar_productos", *args, stdout=out)
        return out.getvalue()

    def group_of(self, code):
        return Product.objects.get(code=code).group_id


class AgruparProductosTests(ProductoAgrupadoTestCase):
    def ssd_pair(self, cyc_price="312.91", imp_price="320.00"):
        self.product("C1", cyc_price, company=self.cyc, brand=self.wd, category=self.ssd,
                     name="SSD 1TB WESTERN DIGITAL BLUE SN580 (PN:WDS100T3B0E)")
        self.product("I1", imp_price, company=self.imp, brand=self.wd, category=self.ssd,
                     name="Unidad Ssd Western Digital Blue 1tb (wds100t3b0e) Nvme")

    def test_e1_mismo_mpn_en_dos_tiendas_se_agrupa(self):
        self.ssd_pair()

        self.agrupar()

        group = ProductGroup.objects.get()
        self.assertEqual(group.mpn, "wds100t3b0e")
        self.assertEqual(self.group_of("C1"), group.pk)
        self.assertEqual(self.group_of("I1"), group.pk)

    def test_e2_idempotente(self):
        self.ssd_pair()
        self.agrupar()
        before = list(Product.objects.order_by("code").values_list("code", "group_id"))

        output = self.agrupar()

        self.assertIn("0 grupos nuevos, 0 asignados, 0 liberados, 0 grupos borrados", output)
        self.assertEqual(list(Product.objects.order_by("code").values_list("code", "group_id")), before)

    def test_e3_contencion_para_tienda_sin_mpn(self):
        self.product("I1", "318.36", company=self.imp, brand=self.samsung, category=self.monitors,
                     name="Monitor Samsung 24 Pulgadas (ls24c310ealxpe) Ips")
        self.product("C1", "319.00", company=self.cyc, brand=self.samsung, category=self.monitors,
                     name="MONITOR SAMSUNG 24 (PN:LS24C310EALXPE)")
        self.product("S1", "319.35", company=self.serco, brand=self.samsung, category=self.monitors,
                     name="MONITOR SAMSUNG LS24C310EALXPE, Essential, 24\" IPS, FHD")

        self.agrupar()

        self.assertIsNotNone(self.group_of("S1"))
        self.assertEqual(self.group_of("S1"), self.group_of("I1"))

    def test_e4_alarma_de_precio_no_agrupa(self):
        self.ssd_pair(cyc_price="530.00", imp_price="1518.00")

        output = self.agrupar("--verbose-alarms")

        self.assertIsNone(self.group_of("C1"))
        self.assertIsNone(self.group_of("I1"))
        self.assertIn("alarma wds100t3b0e: I1", output)

    def test_e5_producto_fijado_no_se_toca(self):
        self.ssd_pair()
        Product.objects.filter(code="C1").update(group_locked=True)

        self.agrupar()

        self.assertIsNone(self.group_of("C1"))
        self.assertFalse(ProductGroup.objects.exists())  # I1 solo no forma grupo (R7)

    def test_r6_una_oferta_por_tienda(self):
        self.ssd_pair()
        self.product("I2", "300.00", company=self.imp, brand=self.wd, category=self.ssd,
                     name="Otra publicación (wds100t3b0e)")

        output = self.agrupar("--verbose-alarms")

        self.assertIsNotNone(self.group_of("I2"))  # la más barata de Impacto
        self.assertIsNone(self.group_of("I1"))
        self.assertIn("duplicado wds100t3b0e: I1 fuera, queda I2", output)

    def test_r9_grupo_que_queda_con_uno_se_borra(self):
        self.ssd_pair()
        self.agrupar()
        # El MPN deja de coincidir (otra marca): I1 sale y C1 queda solo
        Product.objects.filter(code="I1").update(brand=self.samsung)

        self.agrupar()

        self.assertFalse(ProductGroup.objects.exists())
        self.assertIsNone(self.group_of("C1"))

    def test_dry_run_no_guarda(self):
        self.ssd_pair()

        output = self.agrupar("--dry-run")

        self.assertIn("(simulados)", output)
        self.assertFalse(ProductGroup.objects.exists())

    def test_b3_impacto_toma_el_primer_parentesis_valido(self):
        self.assertEqual(
            extract_mpn("impacto", "Tarjeta (gv-n407swf3oc-12gd) Geforce (3 ventiladores)"), "gvn407swf3oc12gd")

    def test_b4_mpn_corto_se_ignora(self):
        self.assertIsNone(extract_mpn("cyccomputer", "Algo (PN: 12)"))
        self.assertIsNone(extract_mpn("sercoplus", "MONITOR SAMSUNG LS24C310EALXPE"))  # sin regla propia


class AirflowUpsertTests(ProductoAgrupadoTestCase):
    def test_e10_upsert_de_airflow_no_toca_el_grupo(self):
        self.product("C1", company=self.cyc, brand=self.wd, category=self.ssd)
        group = ProductGroup.objects.create(mpn="x12345", brand=self.wd, category=self.ssd)
        Product.objects.filter(code="C1").update(group=group, group_locked=True)
        columns = ["code", "company_id", "brand_id", "category_id", "name", "link", "image", "price_usd",
                   "price_pen", "discount_status", "discount", "stock", "datetime_scraper"]
        values = ["C1", self.cyc.pk, self.wd.pk, self.ssd.pk, "nombre", "l", "i", 1, 3.8, False, None, 2,
                  LAST_SCRAPE]
        exclude = ["name", "link", "image", "company_id", "brand_id", "category_id"]
        update = ", ".join(f"{c} = EXCLUDED.{c}" for c in columns if c not in exclude and c != "code")
        sql = (f"INSERT INTO products_product ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))}) "
               f"ON CONFLICT (code) DO UPDATE SET {update}")
        with connection.cursor() as cursor:
            cursor.execute(sql, values)                         # producto existente: upsert
            cursor.execute(sql, ["NUEVO"] + values[1:])         # producto nuevo: INSERT sin group_*

        product = Product.objects.get(code="C1")
        self.assertEqual((product.group_id, product.group_locked, product.stock), (group.pk, True, 2))
        nuevo = Product.objects.get(code="NUEVO")
        self.assertEqual((nuevo.group_id, nuevo.group_locked), (None, False))


class OfertasApiTests(ProductoAgrupadoTestCase):
    def grouped(self):
        group = ProductGroup.objects.create(mpn="gvn407", brand=self.gigabyte, category=self.gpu)
        self.product("I1", "2827.20", company=self.imp, brand=self.gigabyte, stock=1)
        self.product("C1", "2790.00", company=self.cyc, brand=self.gigabyte, stock=0)
        Product.objects.filter(code__in=["I1", "C1"]).update(group=group)
        return group

    def test_e6_detalle_con_ofertas_del_grupo(self):
        self.grouped()

        data = self.client.get(reverse("product-detail", args=["I1"])).data

        self.assertEqual([o["offer_id"] for o in data["offers"]], ["I1", "C1"])  # con stock primero
        self.assertEqual(data["stores_with_stock"], 1)
        self.assertEqual(data["canonical_code"], "C1")
        offer = data["offers"][0]
        self.assertEqual(offer["company"], {"name": "Impacto", "slug": "impacto", "price_base_currency": "USD"})
        self.assertEqual(offer["price_pen"], "2827.20")
        self.assertEqual(set(offer), {"offer_id", "company", "price_pen", "price_usd", "price_pen_source",
                                      "price_usd_source", "fx_rate", "fx_date", "in_stock", "stock", "is_current",
                                      "offer_url", "datetime_scraper", *OFFER_STATS_FIELDS})

    def test_e7_producto_sin_grupo(self):
        self.product("P1")

        data = self.client.get(reverse("product-detail", args=["P1"])).data

        self.assertEqual([o["offer_id"] for o in data["offers"]], ["P1"])
        self.assertEqual(data["canonical_code"], "P1")
        self.assertEqual(data["stores_with_stock"], 1)

    def test_r12_stores_with_stock_en_la_lista(self):
        self.grouped()
        Product.objects.filter(code="C1").update(stock=3)

        response = self.list(brand="gigabyte")

        self.assertEqual({r["code"]: r["stores_with_stock"] for r in response.data["results"]}, {"I1": 2, "C1": 2})

    def test_e8_get_offer(self):
        self.product("P1", company=self.imp, link="https://impacto/p1")

        response = self.client.get(reverse("offer-detail", args=["P1"]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"offer_id": "P1", "offer_url": "https://impacto/p1",
                                         "company": {"name": "Impacto", "slug": "impacto"}})

    def test_e9_click_guarda_sin_datos_personales(self):
        self.product("P1", company=self.imp)

        response = self.client.post(reverse("offer-click", args=["P1"]))

        self.assertEqual(response.status_code, 204)
        click = OfferClick.objects.get()
        self.assertEqual((click.offer_id, click.company_id), ("P1", self.imp.pk))
        self.assertEqual({f.name for f in OfferClick._meta.get_fields()}, {"id", "offer", "company", "clicked_at"})

    def test_b1_oferta_inexistente_404(self):
        self.assertEqual(self.client.get(reverse("offer-detail", args=["NO"])).status_code, 404)
        self.assertEqual(self.client.post(reverse("offer-click", args=["NO"])).status_code, 404)
        self.assertFalse(OfferClick.objects.exists())

    def test_b2_oferta_sin_link(self):
        self.product("P1", link=None)

        self.assertEqual(self.client.get(reverse("offer-detail", args=["P1"])).status_code, 404)
        detail = self.client.get(reverse("product-detail", args=["P1"])).data
        self.assertIsNone(detail["offers"][0]["offer_url"])

    def test_b5_get_a_click_405(self):
        self.product("P1")

        self.assertEqual(self.client.get(reverse("offer-click", args=["P1"])).status_code, 405)

    def test_b6_grupo_sin_ofertas_vigentes(self):
        group = self.grouped()
        old = datetime(2025, 1, 1, 5, 0, tzinfo=timezone.utc)
        Product.objects.filter(group=group).update(datetime_scraper=old)
        self.product("VIGENTE", company=self.imp)  # mantiene el último scrape de Impacto
        self.product("VIGENTE2", company=self.cyc)

        data = self.client.get(reverse("product-detail", args=["I1"])).data

        self.assertEqual(len(data["offers"]), 2)
        self.assertTrue(all(o["is_current"] is False for o in data["offers"]))
        self.assertEqual(data["stores_with_stock"], 0)

    def test_b7_throttling_en_clicks(self):
        self.product("P1")
        url = reverse("offer-click", args=["P1"])
        with override_settings(API_KEY_THROTTLE_RATES={"first-party": "100/min", "external": "60/min"}):
            for _ in range(100):
                self.client.post(url)

            self.assertEqual(self.client.post(url).status_code, 429)

    def test_detalle_con_grupo_en_consultas_fijas(self):
        self.grouped()

        with self.assertNumQueries(3):  # clave + oferta + grupo
            self.client.get(reverse("product-detail", args=["I1"]))


class AdminCorreccionManualTests(ProductoAgrupadoTestCase):
    def test_r8_cambiar_grupo_en_el_admin_fija_el_producto(self):
        admin_user = User.objects.create_superuser("admin", "a@a.a", "x")
        self.client.force_login(admin_user)
        self.product("C1", company=self.cyc, brand=self.wd, category=self.ssd)
        group = ProductGroup.objects.create(brand=self.wd, category=self.ssd)
        product = Product.objects.get(code="C1")
        url = reverse("admin:products_product_change", args=["C1"])
        form = {f: getattr(product, f) if getattr(product, f) is not None else "" for f in
                ["code", "name", "link", "image", "price_usd", "price_pen", "discount", "stock"]}
        form.update({"company": self.cyc.pk, "brand": self.wd.pk, "category": self.ssd.pk, "group": group.pk,
                     "datetime_scraper_0": "2025-01-20", "datetime_scraper_1": "05:00:00",
                     "discount_status": "unknown", "price_usd_source": "store"})

        response = self.client.post(url, form)

        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and
                         response.context["adminform"].form.errors)
        product.refresh_from_db()
        self.assertEqual((product.group_id, product.group_locked), (group.pk, True))


# ---------------------------------------------------------------------------------------------------------------
# Spec specs/home-precios.md (BE-025, BE-041, BE-042) — moneda principal US$
# ---------------------------------------------------------------------------------------------------------------

class HomePreciosTests(PriceStatsTestCase):
    def history(self, code, usd_by_day, **kwargs):
        """Producto vigente con un precio US$ por día de enero 2025 ({día: precio}); el último es el actual."""
        last_day = max(usd_by_day)
        p = self.product(code, usd_by_day[last_day], **kwargs)
        self.prices(p, *[(lima(day), price) for day, price in sorted(usd_by_day.items())])
        return p

    def test_e1_en_su_minimo_de_90_dias(self):
        self.history("MIN", {13: "120", 14: "115", 15: "110", 16: "105", 17: "104", 18: "103", 19: "101", 20: "100"})
        self.refresh()

        response = self.list(at_min_90d="true")

        self.assertEqual(self.codes(response), ["MIN"])
        self.assertTrue(response.data["results"][0]["at_min_90d"])

    def test_e2_precio_que_nunca_cambio_no_esta_en_su_minimo(self):
        self.history("FIJO", {day: "100" for day in range(1, 21)})
        self.refresh()

        self.assertEqual(self.codes(self.list(at_min_90d="true")), [])
        self.assertEqual(self.codes(self.list(at_min_90d="false")), ["FIJO"])

    def test_e3_menos_de_7_dias_no_esta_en_su_minimo(self):
        self.history("NUEVO", {16: "120", 17: "110", 18: "105", 19: "101", 20: "100"})
        self.refresh()

        self.assertEqual(self.codes(self.list(at_min_90d="true")), [])

    def test_e4_sobre_el_minimo(self):
        self.history("P1", {13: "120", 14: "90", 15: "100", 16: "100", 17: "100", 18: "100", 19: "95", 20: "95"})
        self.refresh()

        self.assertFalse(self.detail("P1")["at_min_90d"])

    def test_d1_solo_cuenta_el_precio_en_dolares(self):
        # Mismo precio en US$ todos los días; los soles se mueven con el tipo de cambio de la tienda.
        p = self.product("TC", "100")
        for day, rate in [(14, "3.84"), (15, "3.82"), (16, "3.80"), (17, "3.79"), (18, "3.78"), (19, "3.77"),
                          (20, "3.76")]:
            Price.objects.create(code=p, price_usd=Decimal("100"), price_pen=Decimal("100") * Decimal(rate),
                                 datetime_scraper=lima(day))
        self.refresh()

        data = self.detail("TC")

        self.assertFalse(data["at_min_90d"])
        self.assertEqual(data["price_change_1d_usd"], "0.00")
        self.assertIsNone(data["price_last_changed_at"])

    def test_d1_price_last_changed_at(self):
        self.history("P1", {10: "120", 11: "120", 12: "100", 13: "100", 20: "100"})
        self.refresh()

        self.assertEqual(self.detail("P1")["price_last_changed_at"], "2025-01-12")

    def test_e5_orden_por_mas_bajo_que_su_promedio(self):
        self.history("POCO", {d: p for d, p in zip(range(13, 21), ["105"] * 7 + ["100"])})
        self.history("MUCHO", {d: p for d, p in zip(range(13, 21), ["125"] * 7 + ["100"])})
        self.refresh()

        self.assertEqual(self.codes(self.list(at_min_90d="true", ordering="-below_avg")), ["MUCHO", "POCO"])

    def test_e6_serie_de_30_dias(self):
        p = self.product("P1", "100")
        days = [lima(d, month=12, year=2024) for d in range(11, 32)] + [lima(d) for d in range(1, 21)]
        self.prices(p, *[(moment, "100") for moment in days])
        self.refresh()

        series = self.list(include="series").data["results"][0]["price_series_30d"]

        self.assertEqual(len(series), 30)
        self.assertEqual(series[0], {"date": "2024-12-22", "price_usd": "100.00", "price_pen": "380.00"})
        self.assertEqual(series[-1]["date"], "2025-01-20")

    def test_e7_serie_un_punto_por_dia(self):
        p = self.product("P1", "95")
        self.prices(p, (lima(20, 0, 5), "100"), (lima(20, 0, 30), "95"))

        series = self.list(include="series").data["results"][0]["price_series_30d"]

        self.assertEqual(series, [{"date": "2025-01-20", "price_usd": "95.00", "price_pen": "361.00"}])

    def test_e8_tope_de_24_con_serie(self):
        Product.objects.bulk_create([
            Product(code=f"B{i:03d}", name="x", company=self.store_a, brand=self.asus, category=self.gpu,
                    price_pen=Decimal("1.00"), price_usd=Decimal("1.00"), stock=1, datetime_scraper=LAST_SCRAPE)
            for i in range(30)
        ])

        self.assertEqual(len(self.list(include="series", limit=50).data["results"]), 24)

    def test_e9_series_en_una_consulta_extra(self):
        for i in range(5):
            self.history(f"P{i}", {19: "100", 20: "90"})
        self.refresh()

        with self.assertNumQueries(4):  # clave + count + página + series
            self.list(include="series")

    def test_e10_origen_del_precio(self):
        self.history("P1", {20: "100"})

        item = self.list().data["results"][0]
        detail = self.detail("P1")

        self.assertEqual((item["price_pen_source"], item["price_usd_source"]), ("store", "store"))
        self.assertEqual((detail["offers"][0]["price_pen_source"], detail["offers"][0]["price_usd_source"]),
                         ("store", "store"))

    def test_e11_sin_include_no_hay_serie(self):
        self.product("P1")

        self.assertNotIn("price_series_30d", self.list().data["results"][0])

    def test_b1_at_min_invalido_400(self):
        self.assertEqual(self.list(at_min_90d="talvez").status_code, 400)

    def test_b2_sin_estadisticas(self):
        self.product("P1")

        item = self.list(include="series").data["results"][0]

        self.assertFalse(item["at_min_90d"])
        self.assertEqual(item["price_series_30d"], [])

    def test_b3_no_vigente_no_esta_en_su_minimo(self):
        self.product("VIGENTE")
        self.history("VIEJO", {d: p for d, p in zip(range(1, 9), ["120"] * 7 + ["100"])}, seen=lima(8))
        self.refresh()

        old = next(i for i in self.list(include_stale="true").data["results"] if i["code"] == "VIEJO")

        self.assertFalse(old["at_min_90d"])

    def test_b4_include_desconocido_se_ignora(self):
        self.product("P1")

        self.assertNotIn("price_series_30d", self.list(include="otra").data["results"][0])

    def test_r8_bajaron_hoy_en_dolares(self):
        self.history("BAJA", {19: "110", 20: "100"})
        self.history("SUBE", {19: "100", 20: "105"})
        self.refresh()

        codes = self.codes(self.list(ordering="-price_drop"))

        self.assertEqual(codes[0], "BAJA")
        self.assertEqual(self.detail("BAJA")["price_change_1d_usd"], "-10.00")

    def test_c2_filtro_y_orden_por_dolares(self):
        self.product("BARATO", "100")
        self.product("CARO", "300")

        self.assertEqual(self.codes(self.list(price_usd__gte="200")), ["CARO"])
        self.assertEqual(self.codes(self.list()), ["BARATO", "CARO"])  # orden por defecto price_usd
        self.assertEqual(self.codes(self.list(ordering="-price_usd")), ["CARO", "BARATO"])


# ---------------------------------------------------------------------------------------------------------------
# Spec specs/moneda-usd.md (BE-060 a BE-063): moneda base por tienda, origen del US$ y estadísticas en moneda base
# ---------------------------------------------------------------------------------------------------------------

import importlib

from django.db import IntegrityError, transaction
from django.test.utils import CaptureQueriesContext

from products.models import ExchangeRate


class MonedaUsdTestCase(PriceStatsTestCase):
    """Tiendas en S/ (CGS y una ficticia que también publica US$) y en US$ (Computer Shopper y MemoryKings)."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.cgs = Company.objects.create(name="CGS Computer", price_base_currency="PEN")
        cls.soles = Company.objects.create(name="Tienda Soles", price_base_currency="PEN")
        cls.shopper = Company.objects.create(name="Computer Shopper")
        cls.memory = Company.objects.create(name="MemoryKings")

    def offer(self, code, company, usd, pen, *, source="store", fx_rate=None, fx_date=None, **kwargs):
        """Producto vigente con montos explícitos (la tienda decide cuál es la moneda base)."""
        product = Product.objects.create(
            code=code, name=f"Producto {code}", company=company, brand=self.asus, category=self.gpu,
            price_usd=Decimal(usd), price_pen=Decimal(pen), price_usd_source=source, fx_rate=fx_rate, fx_date=fx_date,
            stock=5, datetime_scraper=LAST_SCRAPE, link="https://tienda/x", **kwargs)
        return product

    def history(self, product, *rows):
        """rows: (día de enero 2025, US$, S/)."""
        for day, usd, pen in rows:
            Price.objects.create(code=product, price_usd=Decimal(usd), price_pen=Decimal(pen),
                                 datetime_scraper=lima(day))


class Be060EsquemaTests(MonedaUsdTestCase):
    def test_b4_fila_insertada_sin_las_columnas_nuevas_queda_store_y_sin_tc(self):
        # El scraper escribe con SQL y no conoce las columnas nuevas (ADR 0006): los defaults vienen de la base.
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO products_product (code, company_id, brand_id, category_id, price_usd, price_pen, "
                "group_locked) VALUES ('SQL1', %s, %s, %s, 10, 37, false)",
                [self.shopper.pk, self.asus.pk, self.gpu.pk])
            cursor.execute("INSERT INTO products_price (code, price_usd, price_pen) VALUES ('SQL1', 10, 37)")
            cursor.execute("INSERT INTO products_company (name) VALUES ('Tienda SQL')")
        product = Product.objects.get(code="SQL1")
        price = Price.objects.get(code_id="SQL1")

        for row in (product, price):
            self.assertEqual((row.price_usd_source, row.fx_rate, row.fx_date), ("store", None, None))
        self.assertEqual(Company.objects.get(name="Tienda SQL").price_base_currency, "USD")

    def test_b1_fx_sin_tipo_de_cambio_lo_rechaza_la_base(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.offer("FX0", self.cgs, "10", "37.5", source="fx")
        product = self.offer("FX1", self.cgs, "10", "37.5")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Price.objects.create(code=product, price_usd=10, price_pen=Decimal("37.5"), price_usd_source="fx",
                                 datetime_scraper=LAST_SCRAPE)

    def test_b1_fx_con_tipo_de_cambio_se_guarda(self):
        product = self.offer("FX2", self.cgs, "279.85", "1050.00", source="fx", fx_rate=Decimal("3.7520"),
                             fx_date=date(2026, 12, 16))
        product.refresh_from_db()

        self.assertEqual((product.price_usd_source, product.fx_rate, product.fx_date),
                         ("fx", Decimal("3.7520"), date(2026, 12, 16)))

    def test_fuente_fuera_de_store_fx_la_rechaza_la_base(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.offer("BAD", self.shopper, "10", "37", source="otra")

    def test_moneda_base_fuera_de_usd_pen_la_rechaza_la_base(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Company.objects.create(name="Mala", price_base_currency="EUR")

    def test_sembrar_tiendas_crea_y_corrige_la_moneda_base_e_es_idempotente(self):
        Company.objects.create(name="Impacto", price_base_currency="PEN")  # como la sembró la versión anterior (BE-078)

        for _ in range(2):
            call_command("sembrar_tiendas", stdout=StringIO())

        bases = dict(Company.objects.values_list("name", "price_base_currency"))
        self.assertEqual(bases["CGS Computer"], "PEN")
        self.assertEqual((bases["Computer Shopper"], bases["MemoryKings"], bases["Impacto"]), ("USD", "USD", "USD"))
        self.assertEqual(Company.objects.filter(name="Impacto").count(), 1)

    def test_r5_refrescar_falla_si_una_tienda_con_fx_no_es_pen(self):
        self.offer("FX", self.shopper, "10", "37.5", source="fx", fx_rate=Decimal("3.75"), fx_date=date(2025, 1, 20))

        with self.assertRaisesMessage(CommandError, "Computer Shopper"):
            self.refresh()

        Company.objects.filter(pk=self.shopper.pk).update(price_base_currency="PEN")
        self.refresh()  # ya no falla

    def test_d5_tabla_de_tipo_de_cambio_con_defaults_en_la_base(self):
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO products_exchangerate (date, sell_rate) VALUES ('2026-12-16', 3.7520)")
        rate = ExchangeRate.objects.get(date=date(2026, 12, 16))

        self.assertEqual((rate.sell_rate, rate.buy_rate, rate.source), (Decimal("3.7520"), None, "sunat"))
        self.assertIsNotNone(rate.fetched_at)


class Be061EstadisticasMonedaBaseTests(MonedaUsdTestCase):
    def test_e6_cgs_mismo_precio_en_soles_con_tc_que_baja_no_cuenta_como_baja(self):
        cgs = self.offer("CGS1", self.cgs, "283.00", "1050.00", source="fx", fx_rate=Decimal("3.7100"),
                         fx_date=date(2025, 1, 20))
        self.history(cgs, (19, "279.85", "1050.00"), (20, "283.00", "1050.00"))
        dropper = self.offer("MK1", self.memory, "160.00", "608.00")
        self.history(dropper, (19, "176.00", "668.80"), (20, "160.00", "608.00"))
        self.refresh()

        data = self.detail("CGS1")

        self.assertEqual((data["price_change_1d_pen"], data["price_change_1d_pct"]), ("0.00", "0.00"))
        self.assertIsNone(data["price_change_1d_usd"])  # R6: solo la moneda de estadística
        self.assertEqual(self.codes(self.list(ordering="-price_drop"))[0], "MK1")
        self.assertIsNone(Product.objects.get(code="CGS1").stats.price_last_changed_at)

    def test_e7_tienda_en_soles_cambia_su_tc_pero_no_su_precio_en_soles(self):
        imp = self.offer("IMP1", self.soles, "234.35", "808.50")
        self.history(imp, (19, "231.00", "808.50"), (20, "234.35", "808.50"))
        self.refresh()

        data = self.detail("IMP1")

        self.assertEqual(data["stats_currency"], "PEN")
        self.assertEqual((data["price_change_1d_pen"], data["price_change_1d_pct"]), ("0.00", "0.00"))
        self.assertIsNone(data["price_last_changed_at"])

    def test_e7b_impacto_cambia_su_tasa_pero_no_su_precio_en_dolares(self):
        call_command("sembrar_tiendas", stdout=StringIO())
        imp = self.offer("IMP7B", Company.objects.get(name="Impacto"), "231.00", "796.95")
        self.history(imp, (19, "231.00", "808.50"), (20, "231.00", "796.95"))
        self.refresh()

        data = self.detail("IMP7B")

        self.assertEqual(data["stats_currency"], "USD")
        self.assertEqual((data["price_change_1d_usd"], data["price_change_1d_pct"]), ("0.00", "0.00"))
        self.assertIsNone(data["price_last_changed_at"])

    def test_e8_memorykings_baja_en_dolares(self):
        mk = self.offer("MK1", self.memory, "160.00", "608.00")
        self.history(mk, (19, "176.00", "668.80"), (20, "160.00", "608.00"))
        flat = self.offer("FLAT", self.memory, "50.00", "190.00")
        self.history(flat, (19, "50.00", "190.00"), (20, "50.00", "190.00"))
        self.refresh()

        data = self.detail("MK1")

        self.assertEqual(data["stats_currency"], "USD")
        self.assertEqual((data["price_change_1d_usd"], data["price_change_1d_pct"]), ("-16.00", "-9.09"))
        self.assertIsNone(data["price_change_1d_pen"])
        self.assertEqual(self.codes(self.list(ordering="-price_drop")), ["MK1", "FLAT"])

    def test_d2_bajas_menores_al_umbral_no_cuentan(self):
        big = self.offer("BIG", self.memory, "98.00", "372.40")
        self.history(big, (19, "100.00", "380.00"), (20, "98.00", "372.40"))
        tiny = self.offer("TINY", self.memory, "99.70", "378.86")  # -0,3 %
        self.history(tiny, (19, "100.00", "380.00"), (20, "99.70", "378.86"))
        flat = self.offer("FLAT", self.memory, "50.00", "190.00")
        self.history(flat, (19, "50.00", "190.00"), (20, "50.00", "190.00"))
        self.refresh()

        # TINY (-0,3 %) queda con los que no bajaron, ordenado por precio, detrás de FLAT.
        self.assertEqual(self.codes(self.list(ordering="-price_drop")), ["BIG", "FLAT", "TINY"])
        self.assertEqual(self.detail("TINY")["price_change_1d_pct"], "-0.30")

    def test_e9_estadisticas_en_soles_y_usd_null_para_cgs(self):
        cgs = self.offer("CGS1", self.cgs, "279.85", "1050.00", source="fx", fx_rate=Decimal("3.7520"),
                         fx_date=date(2025, 1, 20))
        self.history(cgs, (18, "281.00", "1060.00"), (19, "280.00", "1050.00"), (20, "279.85", "1050.00"))
        self.refresh()

        data = self.detail("CGS1")

        self.assertEqual((data["price_usd_source"], data["fx_rate"], data["fx_date"]),
                         ("fx", "3.7520", "2025-01-20"))
        self.assertEqual(data["price_pen_source"], "store")
        self.assertEqual(data["stats_currency"], "PEN")
        self.assertEqual((data["price_min_90d_pen"], data["price_max_90d_pen"], data["price_avg_90d_pen"]),
                         ("1050.00", "1060.00", "1053.33"))
        self.assertEqual((data["price_min_90d_usd"], data["price_max_90d_usd"], data["price_avg_90d_usd"]),
                         (None, None, None))
        self.assertEqual(data["company"]["price_base_currency"], "PEN")

    def test_producto_store_sin_tc_trae_fx_null(self):
        self.offer("MK1", self.memory, "176.00", "619.50")

        item = self.list().data["results"][0]

        self.assertEqual((item["price_usd_source"], item["fx_rate"], item["fx_date"]), ("store", None, None))

    def test_b6_un_solo_dia_de_historial(self):
        cgs = self.offer("CGS1", self.cgs, "279.85", "1050.00", source="fx", fx_rate=Decimal("3.7520"),
                         fx_date=date(2025, 1, 20))
        self.history(cgs, (20, "279.85", "1050.00"))
        other = self.offer("MK1", self.memory, "160.00", "608.00")
        self.history(other, (20, "160.00", "608.00"))
        self.refresh()

        for code in ("CGS1", "MK1"):
            data = self.detail(code)
            self.assertEqual((data["price_change_1d_usd"], data["price_change_1d_pen"], data["price_change_1d_pct"]),
                             (None, None, None))
        self.assertEqual(self.codes(self.list(ordering="-price_drop")), ["MK1", "CGS1"])  # por precio, sin baja

    def test_b7_tienda_pasa_de_publicar_usd_a_solo_soles(self):
        cgs = self.offer("CGS1", self.cgs, "283.00", "1060.00", source="fx", fx_rate=Decimal("3.7456"),
                         fx_date=date(2025, 1, 20))
        Price.objects.create(code=cgs, price_usd=Decimal("284.00"), price_pen=Decimal("1070.00"),
                             price_usd_source="store", datetime_scraper=lima(19))
        Price.objects.create(code=cgs, price_usd=Decimal("283.00"), price_pen=Decimal("1060.00"),
                             price_usd_source="fx", fx_rate=Decimal("3.7456"), fx_date=date(2025, 1, 20),
                             datetime_scraper=lima(20))
        self.refresh()

        data = self.detail("CGS1")
        points = self.client.get(reverse("price-list"), {"code": "CGS1"}).data

        self.assertEqual(data["stats_currency"], "PEN")
        self.assertEqual((data["price_min_90d_pen"], data["price_max_90d_pen"]), ("1060.00", "1070.00"))
        self.assertEqual(data["price_change_1d_pen"], "-10.00")
        self.assertEqual([(p["price_usd_source"], p["fx_rate"]) for p in points], [("store", None), ("fx", "3.7456")])

    def test_at_min_90d_y_below_avg_en_la_moneda_de_estadistica(self):
        # Tienda en soles: bajando hasta su mínimo; los US$ suben (cambió su TC): sigue "en su mínimo" en soles.
        imp = self.offer("IMP1", self.soles, "240.00", "800.00")
        self.history(imp, *[(day, str(230 + day), str(900 - 5 * day)) for day in range(13, 20)], (20, "240.00", "800.00"))
        self.refresh()

        self.assertTrue(self.detail("IMP1")["at_min_90d"])
        self.assertEqual(self.codes(self.list(at_min_90d="true")), ["IMP1"])
        self.assertEqual(self.codes(self.list(ordering="-below_avg"))[0], "IMP1")

    def test_estadisticas_en_usd_para_tienda_base_usd_dejan_soles_en_null(self):
        mk = self.offer("MK1", self.memory, "160.00", "608.00")
        self.history(mk, (19, "176.00", "668.80"), (20, "160.00", "608.00"))
        self.refresh()

        data = self.detail("MK1")

        self.assertEqual((data["price_min_90d_usd"], data["price_min_90d_pen"]), ("160.00", None))


class Be062Be063ApiTests(MonedaUsdTestCase):
    def test_e10_ordenar_por_price_usd_mezcla_fx_y_store(self):
        self.offer("FX", self.cgs, "22.00", "82.54", source="fx", fx_rate=Decimal("3.7520"), fx_date=date(2025, 1, 20))
        self.offer("ST", self.memory, "20.00", "75.00")

        self.assertEqual(self.codes(self.list(ordering="price_usd")), ["ST", "FX"])
        self.assertEqual(self.codes(self.list(price_usd__gte="21")), ["FX"])

    def test_b_company_list_expone_la_moneda_base(self):
        rows = {row["name"]: row["price_base_currency"] for row in self.client.get(reverse("company-list")).data}

        self.assertEqual((rows["CGS Computer"], rows["Tienda Soles"], rows["MemoryKings"]), ("PEN", "PEN", "USD"))

    def test_be063_ofertas_de_tiendas_con_distinta_moneda_base_traen_sus_estadisticas(self):
        group = ProductGroup.objects.create(mpn="abc1234", brand=self.asus, category=self.gpu)
        cgs = self.offer("CGS1", self.cgs, "279.85", "1050.00", source="fx", fx_rate=Decimal("3.7520"),
                         fx_date=date(2025, 1, 20))
        self.history(cgs, (19, "280.00", "1060.00"), (20, "279.85", "1050.00"))
        mk = self.offer("MK1", self.memory, "176.00", "619.50")
        self.history(mk, (19, "190.00", "700.00"), (20, "176.00", "619.50"))
        Product.objects.filter(code__in=["CGS1", "MK1"]).update(group=group)
        self.refresh()

        offers = {o["offer_id"]: o for o in self.detail("MK1")["offers"]}

        cgs_offer, mk_offer = offers["CGS1"], offers["MK1"]
        self.assertEqual((cgs_offer["stats_currency"], cgs_offer["price_usd_source"], cgs_offer["fx_rate"],
                          cgs_offer["fx_date"]), ("PEN", "fx", "3.7520", "2025-01-20"))
        self.assertEqual((cgs_offer["price_min_90d_pen"], cgs_offer["price_min_90d_usd"],
                          cgs_offer["price_change_1d_pen"], cgs_offer["price_change_1d_pct"]),
                         ("1050.00", None, "-10.00", "-0.94"))
        self.assertEqual((mk_offer["stats_currency"], mk_offer["price_min_90d_usd"], mk_offer["price_min_90d_pen"],
                          mk_offer["price_change_1d_usd"], mk_offer["price_change_1d_pct"]),
                         ("USD", "176.00", None, "-14.00", "-7.37"))
        self.assertEqual(cgs_offer["company"]["price_base_currency"], "PEN")

    def test_be063_oferta_sin_estadisticas_las_trae_null(self):
        self.offer("NEW", self.memory, "10.00", "37.00")  # sin refrescar la vista

        offer = self.detail("NEW")["offers"][0]

        self.assertIsNone(offer["stats_currency"])
        self.assertIsNone(offer["price_min_90d_usd"])
        self.assertFalse(offer["at_min_90d"])

    def test_be063_detalle_con_dos_tiendas_en_consultas_fijas(self):
        group = ProductGroup.objects.create(mpn="abc1234", brand=self.asus, category=self.gpu)
        for code, company in (("A1", self.cgs), ("B1", self.memory), ("C1", self.soles), ("D1", self.shopper)):
            self.history(self.offer(code, company, "100.00", "380.00"), (19, "100.00", "380.00"),
                         (20, "100.00", "380.00"))
        Product.objects.filter(code__in=["A1", "B1", "C1", "D1"]).update(group=group)
        self.refresh()

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse("product-detail", args=["A1"]))

        self.assertEqual(len(response.data["offers"]), 4)
        self.assertLessEqual(len(queries), 4)

    def test_b03_prices_trae_origen_y_tipo_de_cambio(self):
        cgs = self.offer("CGS1", self.cgs, "279.85", "1050.00", source="fx", fx_rate=Decimal("3.7520"),
                         fx_date=date(2025, 1, 20))
        Price.objects.create(code=cgs, price_usd=Decimal("279.85"), price_pen=Decimal("1050.00"),
                             price_usd_source="fx", fx_rate=Decimal("3.7520"), fx_date=date(2025, 1, 20),
                             datetime_scraper=lima(20))

        point = self.client.get(reverse("price-list"), {"code": "CGS1"}).data[0]

        self.assertEqual((point["price_usd_source"], point["fx_rate"]), ("fx", "3.7520"))


class PriceDropFilterTests(MonedaUsdTestCase):
    """B-88: filtro `price_drop` para "Bajaron hoy"; `ordering=-price_drop` ordena pero no filtra (R8)."""

    def setUp(self):
        super().setUp()
        mk = self.offer("MK1", self.memory, "160.00", "608.00")
        self.history(mk, (19, "176.00", "668.80"), (20, "160.00", "608.00"))  # E8: -9,09 %
        cgs = self.offer("CGS1", self.cgs, "283.00", "1050.00", source="fx", fx_rate=Decimal("3.71"),
                         fx_date=date(2025, 1, 20))
        self.history(cgs, (19, "279.85", "1050.00"), (20, "283.00", "1050.00"))  # E6: 0 %
        tiny = self.offer("TINY", self.memory, "99.70", "378.86")
        self.history(tiny, (19, "100.00", "380.00"), (20, "99.70", "378.86"))  # -0,3 %: bajo el umbral
        one = self.offer("ONE", self.memory, "10.00", "38.00")
        self.history(one, (20, "10.00", "38.00"))  # B6: sin día anterior
        self.refresh()

    def test_e8_solo_las_bajas_sobre_el_umbral(self):
        self.assertEqual(self.codes(self.list(price_drop="true")), ["MK1"])

    def test_e6_b6_sin_cambio_y_sin_dia_anterior_no_aparecen(self):
        codes = self.codes(self.list(price_drop="true"))

        self.assertNotIn("CGS1", codes)
        self.assertNotIn("ONE", codes)

    def test_false_trae_el_resto_y_el_orden_no_filtra(self):
        self.assertEqual(set(self.codes(self.list(price_drop="false"))), {"CGS1", "TINY", "ONE"})
        self.assertEqual(len(self.codes(self.list(ordering="-price_drop"))), 4)

    def test_valor_invalido_da_400(self):
        self.assertEqual(self.list(price_drop="talvez").status_code, 400)


# ---------------------------------------------------------------------------------------------------------------
# Spec specs/carga-scraper.md (BE-051, BE-064): products_scraperun, scrape-status y cierre del pipeline
# ---------------------------------------------------------------------------------------------------------------

from unittest import mock

from django.test import override_settings

from django.db import connections
from rest_framework.test import APIClient

from products.models import ScrapeRun
from products.pipeline import ADVISORY_LOCK_KEY


def utc(day, hour=11):
    return datetime(2026, 12, day, hour, 0, tzinfo=timezone.utc)


class ScrapeRunTableTests(PublicCatalogTestCase):
    def test_be051_insert_por_sql_usa_los_defaults_de_la_base(self):
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO products_scraperun (started_at) VALUES ('2026-12-18T11:00:00Z')")
        run = ScrapeRun.objects.get()

        self.assertEqual((run.status, run.stores, run.loaded_at, run.finished_at), ("running", {}, None, None))

    def test_be051_check_de_status(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            ScrapeRun.objects.create(started_at=utc(18), status="listo")


class ScrapeStatusRunsTests(PublicCatalogTestCase):
    def status(self):
        return self.client.get(reverse("scrape-status")).json()

    def test_e6_devuelve_el_finished_at_de_la_ultima_corrida_cerrada_ok_o_partial(self):
        ScrapeRun.objects.create(started_at=utc(16), status="ok", finished_at=utc(16, 12))
        ScrapeRun.objects.create(started_at=utc(17), status="partial", finished_at=utc(17, 12))

        self.assertEqual(self.status(), {"finished_at": "2026-12-17T12:00:00Z"})

    def test_e5_una_corrida_failed_o_sin_cerrar_no_cambia_la_hora(self):
        ScrapeRun.objects.create(started_at=utc(16), status="ok", finished_at=utc(16, 12))
        ScrapeRun.objects.create(started_at=utc(17), status="failed", loaded_at=utc(17, 11))
        ScrapeRun.objects.create(started_at=utc(18), status="ok")  # B5: el cierre falló, finished_at nulo

        self.assertEqual(self.status(), {"finished_at": "2026-12-16T12:00:00Z"})

    def test_con_corridas_pero_ninguna_cerrada_es_null_sin_respaldo(self):
        company = Company.objects.create(name="Tienda A")
        product = make_product("P1", company, Brand.objects.create(name="Asus"), Category.objects.create(name="L"))
        Price.objects.create(code=product, price_usd=1, price_pen=Decimal("3.70"), datetime_scraper=utc(15))
        ScrapeRun.objects.create(started_at=utc(18), status="failed")

        self.assertEqual(self.status(), {"finished_at": None})

    def test_sin_corridas_conserva_el_respaldo_de_datetime_scraper(self):
        company = Company.objects.create(name="Tienda A")
        product = make_product("P1", company, Brand.objects.create(name="Asus"), Category.objects.create(name="L"))
        Price.objects.create(code=product, price_usd=1, price_pen=Decimal("3.70"), datetime_scraper=utc(15))

        self.assertEqual(self.status(), {"finished_at": "2026-12-15T11:00:00Z"})


@override_settings(PIPELINE_SECRET="s3creto")
class CerrarCorridaTests(PublicCatalogTestCase):
    def url(self, run_id):
        return reverse("scrape-run-close", args=[run_id])

    def run_ok(self, status="ok"):
        return ScrapeRun.objects.create(started_at=utc(18), status=status)

    def test_e6_cerrar_corrida_ejecuta_los_pasos_en_orden_y_pone_finished_at(self):
        run = self.run_ok()
        calls = []
        with mock.patch("products.pipeline.call_command", side_effect=lambda name, **kw: calls.append(name)):
            call_command("cerrar_corrida", str(run.pk), stdout=StringIO())

        run.refresh_from_db()
        self.assertEqual(calls, ["refrescar_estadisticas"])  # homologacion R12
        self.assertIsNotNone(run.finished_at)

    def test_cerrar_corrida_con_la_base_real_refresca_y_pone_finished_at(self):
        run = self.run_ok("partial")

        call_command("cerrar_corrida", str(run.pk), stdout=StringIO())

        run.refresh_from_db()
        self.assertIsNotNone(run.finished_at)
        self.assertEqual(self.client.get(reverse("scrape-status")).json()["finished_at"],
                         run.finished_at.strftime("%Y-%m-%dT%H:%M:%S.%fZ"))

    def test_b5_si_un_paso_falla_finished_at_queda_nulo(self):
        run = self.run_ok()

        with mock.patch("products.pipeline.call_command", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                call_command("cerrar_corrida", str(run.pk), stdout=StringIO())

        run.refresh_from_db()
        self.assertIsNone(run.finished_at)

    def test_r9_no_cierra_corridas_failed_o_running(self):
        for status in ("failed", "running"):
            run = self.run_ok(status)
            with self.assertRaises(CommandError):
                call_command("cerrar_corrida", str(run.pk), stdout=StringIO())
            run.refresh_from_db()
            self.assertIsNone(run.finished_at)

    def test_corrida_inexistente_da_error(self):
        with self.assertRaises(CommandError):
            call_command("cerrar_corrida", "999", stdout=StringIO())

    def test_endpoint_sin_secreto_o_con_secreto_malo_da_403(self):
        run = self.run_ok()

        self.assertEqual(self.client.post(self.url(run.pk)).status_code, 403)
        self.assertEqual(self.client.post(self.url(run.pk), headers={"x-pipeline-secret": "otro"}).status_code, 403)
        run.refresh_from_db()
        self.assertIsNone(run.finished_at)

    @override_settings(PIPELINE_SECRET="")
    def test_endpoint_sin_secreto_configurado_esta_deshabilitado(self):
        run = self.run_ok()

        self.assertEqual(self.client.post(self.url(run.pk), headers={"x-pipeline-secret": ""}).status_code, 403)

    def test_endpoint_cierra_la_corrida(self):
        run = self.run_ok()
        with mock.patch("products.pipeline.call_command"):
            response = self.client.post(self.url(run.pk), headers={"x-pipeline-secret": "s3creto"})

        run.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"id", "finished_at"})
        self.assertIsNotNone(run.finished_at)

    def test_endpoint_404_409_y_500(self):
        header = {"x-pipeline-secret": "s3creto"}
        self.assertEqual(self.client.post(self.url(999), headers=header).status_code, 404)
        failed = self.run_ok("failed")
        self.assertEqual(self.client.post(self.url(failed.pk), headers=header).status_code, 409)
        run = self.run_ok()
        with mock.patch("products.pipeline.call_command", side_effect=RuntimeError("boom")):
            response = self.client.post(self.url(run.pk), headers=header)
        run.refresh_from_db()
        self.assertEqual(response.status_code, 500)
        self.assertIsNone(run.finished_at)  # B5

    def test_endpoint_500_no_filtra_el_detalle_del_error(self):
        run = self.run_ok()
        with mock.patch("products.pipeline.call_command", side_effect=RuntimeError("secreto-interno")):
            response = self.client.post(self.url(run.pk), headers={"x-pipeline-secret": "s3creto"})

        self.assertEqual(response.json(), {"detail": "Pipeline failed"})

    def test_endpoint_no_exige_csrf(self):
        run = self.run_ok()
        client = APIClient(enforce_csrf_checks=True)
        with mock.patch("products.pipeline.call_command"):
            response = client.post(self.url(run.pk), headers={"x-pipeline-secret": "s3creto"})

        self.assertEqual(response.status_code, 200)

    def test_un_solo_cierre_a_la_vez(self):
        run = self.run_ok()
        other = connections.create_connection("default")  # otra sesión de PostgreSQL
        try:
            with other.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_lock(%s)", [ADVISORY_LOCK_KEY])
            response = self.client.post(self.url(run.pk), headers={"x-pipeline-secret": "s3creto"})
            with self.assertRaises(CommandError):
                call_command("cerrar_corrida", str(run.pk), stdout=StringIO())
            with other.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [ADVISORY_LOCK_KEY])
        finally:
            other.close()

        run.refresh_from_db()
        self.assertEqual(response.status_code, 409)
        self.assertIn("cerrando", response.json()["detail"])
        self.assertIsNone(run.finished_at)
        with mock.patch("products.pipeline.call_command"):  # liberado: ya se puede cerrar
            self.assertEqual(self.client.post(self.url(run.pk), headers={"x-pipeline-secret": "s3creto"}).status_code, 200)

    def test_el_candado_se_libera_aunque_falle_el_cierre(self):
        run = self.run_ok()
        with mock.patch("products.pipeline.call_command", side_effect=RuntimeError("boom")):
            self.client.post(self.url(run.pk), headers={"x-pipeline-secret": "s3creto"})
        other = connections.create_connection("default")
        try:
            with other.cursor() as cursor:
                cursor.execute("SELECT pg_try_advisory_lock(%s)", [ADVISORY_LOCK_KEY])
                self.assertTrue(cursor.fetchone()[0])
        finally:
            other.close()

    def test_endpoint_solo_acepta_post(self):
        run = self.run_ok()

        self.assertEqual(self.client.get(self.url(run.pk), headers={"x-pipeline-secret": "s3creto"}).status_code, 405)

    def test_endpoint_no_tiene_throttling(self):
        run = self.run_ok("failed")
        cache.clear()
        for _ in range(105):
            response = self.client.post(self.url(run.pk), headers={"x-pipeline-secret": "s3creto"})
        self.assertEqual(response.status_code, 409)  # nunca 429


# ---------------------------------------------------------------------------------------------------------------
# Specs mpn-producto (BE-066), imagenes-s3 (BE-068), homologacion-productos (BE-071), tienda-compuvision (BE-065)
# ---------------------------------------------------------------------------------------------------------------

from products.models import MatchDecision


class Be066MpnTests(ProductoAgrupadoTestCase):
    def test_e1_columna_mpn_nullable_y_las_filas_sin_mpn_quedan_null(self):
        with connection.cursor() as cursor:  # el scraper inserta con SQL sin conocer la columna (ADR 0006)
            cursor.execute(
                "INSERT INTO products_product (code, company_id, brand_id, category_id, price_usd, price_pen, "
                "group_locked) VALUES ('SQL1', %s, %s, %s, 10, 37, false)",
                [self.cyc.pk, self.wd.pk, self.ssd.pk])
            cursor.execute("UPDATE products_product SET mpn = 'PS-TPT-1200FNFAGG-3' WHERE code = 'SQL1'")
        field = Product._meta.get_field("mpn")

        self.assertEqual((field.null, field.max_length), (True, 80))
        self.assertEqual(Product.objects.get(code="SQL1").mpn, "PS-TPT-1200FNFAGG-3")
        self.product("C1", company=self.cyc, brand=self.wd, category=self.ssd)
        self.assertIsNone(Product.objects.get(code="C1").mpn)

    def test_e5_mpn_de_la_columna_agrupa_aunque_cambien_mayusculas_y_guiones(self):
        self.product("C1", "300", company=self.cyc, brand=self.wd, category=self.ssd, name="SSD uno sin regex")
        self.product("I1", "310", company=self.imp, brand=self.wd, category=self.ssd, name="SSD otro sin regex")
        Product.objects.filter(code="C1").update(mpn="BX80715-12700KF")
        Product.objects.filter(code="I1").update(mpn="bx8071512700kf")

        self.agrupar()

        self.assertIsNotNone(self.group_of("C1"))
        self.assertEqual(self.group_of("C1"), self.group_of("I1"))

    def test_e5_la_columna_manda_sobre_la_regex_del_nombre(self):
        self.assertEqual(extract_mpn("impacto", "Algo (wds100t3b0e)", "WDS-OTRO-1"), "wdsotro1")

    def test_e6_sin_mpn_en_la_columna_se_agrupa_por_la_regex_del_nombre(self):
        self.product("C1", "300", company=self.cyc, brand=self.wd, category=self.ssd,
                     name="SSD 1TB WESTERN DIGITAL BLUE SN580 (PN:WDS100T3B0E)")
        self.product("I1", "310", company=self.imp, brand=self.wd, category=self.ssd,
                     name="Unidad Ssd Western Digital Blue 1tb (wds100t3b0e) Nvme")

        self.agrupar()

        self.assertIsNotNone(self.group_of("C1"))
        self.assertEqual(self.group_of("C1"), self.group_of("I1"))

    def test_r4_mpn_de_la_columna_demasiado_corto_cae_a_la_regex(self):
        self.assertEqual(extract_mpn("cyccomputer", "X (PN:WDS100T3B0E)", "V3"), "wds100t3b0e")
        self.assertIsNone(extract_mpn("sercoplus", "Sin regla", "V3"))
        self.assertIsNone(extract_mpn("sercoplus", "Sin regla", None))

    def test_r6_grupo_fijado_a_mano_no_se_mueve_por_un_mpn_nuevo(self):
        self.product("C1", "300", company=self.cyc, brand=self.wd, category=self.ssd, name="SSD uno")
        self.product("I1", "310", company=self.imp, brand=self.wd, category=self.ssd, name="SSD otro")
        manual = ProductGroup.objects.create(brand=self.wd, category=self.ssd)
        Product.objects.filter(code="C1").update(mpn="WDS100T3B0E", group=manual, group_locked=True)
        Product.objects.filter(code="I1").update(mpn="WDS100T3B0E")

        self.agrupar()

        self.assertEqual(self.group_of("C1"), manual.pk)
        self.assertIsNone(self.group_of("I1"))


class Be068ImageSourceTests(MonedaUsdTestCase):
    def test_d1_image_source_nullable_y_el_upsert_sql_sin_ella_funciona(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO products_product (code, company_id, brand_id, category_id, price_usd, price_pen, "
                "group_locked) VALUES ('SQL2', %s, %s, %s, 10, 37, false)",
                [self.shopper.pk, self.asus.pk, self.gpu.pk])
        field = Product._meta.get_field("image_source")

        self.assertEqual((field.null, field.max_length), (True, 300))
        self.assertIsNone(Product.objects.get(code="SQL2").image_source)

    def test_image_url_de_la_api_devuelve_image_tal_cual(self):
        product = self.offer("IMG", self.shopper, "10", "37.5", image="https://img.compufinder.pe/products/ab.jpg",
                             image_source="https://cdn.tienda/foto.jpg")
        response = self.client.get(reverse("product-detail", args=[product.code]))

        self.assertEqual(response.data["image_url"], "https://img.compufinder.pe/products/ab.jpg")
        self.assertNotIn("image_source", response.data)


class Be071HomologacionTests(ProductoAgrupadoTestCase):
    def test_d2_group_source_nullable_con_check_mpn_llm_manual(self):
        self.product("C1", company=self.cyc, brand=self.wd, category=self.ssd)
        self.assertIsNone(Product.objects.get(code="C1").group_source)
        for value in ("mpn", "llm", "manual", None):
            Product.objects.filter(code="C1").update(group_source=value)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.filter(code="C1").update(group_source="otro")

    def test_d3_matchdecision_defaults_en_la_base_y_par_unico(self):
        self.product("C1", company=self.cyc, brand=self.wd, category=self.ssd)
        self.product("I1", company=self.imp, brand=self.wd, category=self.ssd)
        with connection.cursor() as cursor:  # el scraper escribe con SQL (ADR 0006)
            cursor.execute(
                "INSERT INTO products_matchdecision (offer_code, candidate_code, match, confidence, model, "
                "offer_name_hash, candidate_name_hash) VALUES ('C1', 'I1', true, 0.915, 'modelo-x', 'h1', 'h2')")
        decision = MatchDecision.objects.get()

        self.assertEqual((decision.match, decision.confidence, decision.reason), (True, Decimal("0.915"), ""))
        self.assertIsNotNone(decision.decided_at)
        self.assertIsNone(decision.offer_mpn)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MatchDecision.objects.create(offer_id="C1", candidate_id="I1", match=False, confidence=Decimal("0.5"),
                                         model="m", offer_name_hash="a", candidate_name_hash="b")

    def test_d3_confianza_fuera_de_0_a_1_la_rechaza_la_base(self):
        self.product("C1", company=self.cyc, brand=self.wd, category=self.ssd)
        self.product("I1", company=self.imp, brand=self.wd, category=self.ssd)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MatchDecision.objects.create(offer_id="C1", candidate_id="I1", match=True, confidence=Decimal("1.5"),
                                         model="m", offer_name_hash="a", candidate_name_hash="b")

    def test_d2_admin_pone_group_source_manual_al_fijar_un_grupo(self):
        admin_user = User.objects.create_superuser("admin2", "a@a.a", "x")
        self.client.force_login(admin_user)
        self.product("C1", company=self.cyc, brand=self.wd, category=self.ssd)
        group = ProductGroup.objects.create(brand=self.wd, category=self.ssd)
        product = Product.objects.get(code="C1")
        form = {f: getattr(product, f) if getattr(product, f) is not None else "" for f in
                ["code", "name", "link", "image", "price_usd", "price_pen", "discount", "stock"]}
        form.update({"company": self.cyc.pk, "brand": self.wd.pk, "category": self.ssd.pk, "group": group.pk,
                     "datetime_scraper_0": "2025-01-20", "datetime_scraper_1": "05:00:00",
                     "discount_status": "unknown", "price_usd_source": "store"})

        response = self.client.post(reverse("admin:products_product_change", args=["C1"]), form)

        self.assertEqual(response.status_code, 302)
        product.refresh_from_db()
        self.assertEqual((product.group_locked, product.group_source), (True, "manual"))

    def test_d2_accion_separar_y_fijar_pone_manual(self):
        admin_user = User.objects.create_superuser("admin3", "a@a.a", "x")
        self.client.force_login(admin_user)
        self.product("C1", company=self.cyc, brand=self.wd, category=self.ssd)

        self.client.post(reverse("admin:products_product_changelist"),
                         {"action": "separar_y_fijar", "_selected_action": ["C1"]})

        product = Product.objects.get(code="C1")
        self.assertEqual((product.group_locked, product.group_source), (True, "manual"))

    def test_r12_accion_liberar_borra_group_source(self):
        admin_user = User.objects.create_superuser("admin5", "a@a.a", "x")
        self.client.force_login(admin_user)
        self.product("C1", company=self.cyc, brand=self.wd, category=self.ssd)
        group = ProductGroup.objects.create(brand=self.wd, category=self.ssd)
        Product.objects.filter(code="C1").update(group=group, group_locked=True, group_source="manual")

        self.client.post(reverse("admin:products_product_changelist"),
                         {"action": "liberar", "_selected_action": ["C1"]})

        product = Product.objects.get(code="C1")
        self.assertEqual((product.group_id, product.group_locked, product.group_source), (group.pk, False, None))

    def test_r12_cerrar_corrida_no_toca_los_grupos_del_scraper(self):
        # `agrupar_productos` disolvería este grupo: sin MPN y con una sola oferta.
        self.product("C1", company=self.cyc, brand=self.wd, category=self.ssd)
        group = ProductGroup.objects.create(brand=self.wd, category=self.ssd)
        Product.objects.filter(code="C1").update(group=group, group_source="llm")
        run = ScrapeRun.objects.create(started_at=utc(18), status="ok")

        call_command("cerrar_corrida", str(run.pk), stdout=StringIO())

        product = Product.objects.get(code="C1")
        self.assertEqual((product.group_id, product.group_source), (group.pk, "llm"))

    def test_d3_matchdecision_se_ve_en_el_admin(self):
        admin_user = User.objects.create_superuser("admin4", "a@a.a", "x")
        self.client.force_login(admin_user)

        self.assertEqual(self.client.get(reverse("admin:products_matchdecision_changelist")).status_code, 200)


class Be065CompuVisionTests(PublicCatalogTestCase):
    def test_e1_sembrar_tiendas_dos_veces_deja_una_sola_compuvision_en_usd(self):
        for _ in range(2):
            call_command("sembrar_tiendas", stdout=StringIO())

        self.assertEqual(Company.objects.filter(name="CompuVision").count(), 1)
        self.assertEqual(Company.objects.get(name="CompuVision").price_base_currency, "USD")


# ---------------------------------------------------------------------------------------------------------------
# Spec specs/api-keys.md (BE-067)
# ---------------------------------------------------------------------------------------------------------------

from datetime import timedelta as _timedelta

from products.api_keys import _FailedKeyThrottle as FailedKeyThrottle

from django.utils import timezone as dj_timezone

MSG_401 = "Invalid or missing API key."


class Be067ApiKeysTests(PublicCatalogTestCase):
    url = property(lambda self: reverse("category-list"))

    def get(self, key=None, **extra):
        client = APIClient()
        if key is not None:
            extra["HTTP_X_API_KEY"] = key
        return client.get(self.url, **extra)

    def test_e1_clave_first_party_activa_da_200_y_cuenta_contra_esa_clave(self):
        response = self.get(self.api_key)

        self.assertEqual(response.status_code, 200)

    def test_d2_sin_clave_da_401_con_el_mismo_mensaje(self):
        response = self.get()

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], MSG_401)
        self.assertIn("WWW-Authenticate", response)

    def test_d2_todos_los_endpoints_publicos_piden_clave(self):
        client = APIClient()
        for name, kwargs in [("product-list", {}), ("product-discount", {}), ("product-name", {}),
                             ("product-detail", {"args": ["P1"]}), ("company-list", {}), ("brand-list", {}),
                             ("category-list", {}), ("scrape-status", {}), ("price-list", {}), ("stock-list", {}),
                             ("offer-detail", {"args": ["P1"]})]:
            with self.subTest(endpoint=name):
                self.assertEqual(client.get(reverse(name, **kwargs)).status_code, 401)
        self.assertEqual(client.post(reverse("offer-click", args=["P1"])).status_code, 401)

    def test_e2_inexistente_inactiva_o_vencida_dan_el_mismo_401(self):
        revoked, revoked_key = ApiKey.objects.create_key(name="r", tier="first-party")
        ApiKey.objects.filter(pk=revoked.pk).update(revoked=True)
        _, expired_key = ApiKey.objects.create_key(name="v", tier="first-party",
                                                   expiry_date=dj_timezone.now() - _timedelta(seconds=1))
        prefix, _, secret = self.api_key.partition(".")
        for label, key in [("inexistente", "abcdefgh." + "x" * 32), ("revocada", revoked_key),
                           ("vencida", expired_key), ("secreto distinto", f"{prefix}.{'y' * 32}")]:
            with self.subTest(caso=label):
                response = self.get(key)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json(), {"detail": MSG_401})

    def test_b3_clave_con_vencimiento_futuro_funciona(self):
        _, key = ApiKey.objects.create_key(name="f", tier="first-party",
                                           expiry_date=dj_timezone.now() + _timedelta(days=1))

        self.assertEqual(self.get(key).status_code, 200)

    def test_b1_header_mal_formado_da_401_nunca_500(self):
        for value in ["", " ", "sin-punto", "." , " " + self.api_key, self.api_key + " ", "a b.c", "\xe9.\xe9"]:
            with self.subTest(valor=value):
                self.assertEqual(self.get(value).status_code, 401)

    def test_e3_clave_external_que_supera_su_limite_da_429_y_otra_clave_no_se_afecta(self):
        _, external = ApiKey.objects.create_key(name="ext", tier="external")
        with override_settings(API_KEY_THROTTLE_RATES={"first-party": "2000/min", "external": "3/min"}):
            for _ in range(3):
                self.assertEqual(self.get(external).status_code, 200)

            limited = self.get(external)

            self.assertEqual(limited.status_code, 429)
            self.assertIn("Retry-After", limited)
            self.assertEqual(self.get(self.api_key).status_code, 200)  # otra clave, otro contador

    def test_d3_limites_por_defecto_por_tier(self):
        self.assertEqual(settings.API_KEY_THROTTLE_RATES, {"first-party": "2000/min", "external": "60/min"})

    def test_e4_dos_clientes_con_la_misma_ip_y_claves_distintas_tienen_contadores_propios(self):
        _, other = ApiKey.objects.create_key(name="otro", tier="first-party")
        with override_settings(API_KEY_THROTTLE_RATES={"first-party": "2/min", "external": "60/min"}):
            for _ in range(2):
                self.assertEqual(self.get(self.api_key, REMOTE_ADDR="10.0.0.1").status_code, 200)

            self.assertEqual(self.get(self.api_key, REMOTE_ADDR="10.0.0.1").status_code, 429)
            self.assertEqual(self.get(other, REMOTE_ADDR="10.0.0.1").status_code, 200)

    def test_b4_muchos_intentos_invalidos_desde_una_ip_dan_429(self):
        with mock.patch.object(FailedKeyThrottle, "THROTTLE_RATES", {"anon": "5/min"}):
            codes = [self.get("mala.clave", REMOTE_ADDR="10.9.9.9").status_code for _ in range(7)]

        self.assertEqual(codes[:5], [401] * 5)
        self.assertEqual(codes[5:], [429, 429])

    def test_b4_los_pedidos_con_clave_valida_no_cuentan_en_el_limite_por_ip(self):
        with mock.patch.object(FailedKeyThrottle, "THROTTLE_RATES", {"anon": "2/min"}):
            codes = [self.get(self.api_key, REMOTE_ADDR="10.8.8.8").status_code for _ in range(5)]

        self.assertEqual(codes, [200] * 5)

    def test_b2_bearer_invalido_junto_a_una_clave_valida_se_ignora(self):
        response = self.get(self.api_key, HTTP_AUTHORIZATION="Bearer basura")

        self.assertEqual(response.status_code, 200)

    def test_e5_comando_imprime_la_clave_una_vez_y_en_la_base_solo_queda_el_hash(self):
        out = StringIO()

        call_command("crear_api_key", "frontend", "--tier", "first-party", stdout=out)

        key = out.getvalue().strip().splitlines()[-1]
        stored = ApiKey.objects.get(name="frontend")
        self.assertEqual(stored.tier, "first-party")
        self.assertEqual(stored.prefix, key.partition(".")[0])
        self.assertNotIn(key.partition(".")[2], stored.hashed_key)
        self.assertNotIn(key.partition(".")[2], stored.id)
        self.assertEqual(self.get(key).status_code, 200)

    def test_r5_comando_con_expiracion_y_tier_obligatorio(self):
        call_command("crear_api_key", "temporal", "--tier", "external", "--expira", "2030-01-31", stdout=StringIO())

        self.assertEqual(ApiKey.objects.get(name="temporal").expiry_date.date(), date(2030, 1, 31))
        with self.assertRaises(CommandError):
            call_command("crear_api_key", "x", "--tier", "external", "--expira", "31/01/2030", stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command("crear_api_key", "x", stdout=StringIO())

    def test_r6_last_used_at_se_actualiza_como_mucho_una_vez_por_minuto(self):
        key_obj, key = ApiKey.objects.create_key(name="uso", tier="first-party")

        self.get(key)
        key_obj.refresh_from_db()
        first = key_obj.last_used_at
        self.get(key)
        key_obj.refresh_from_db()

        self.assertIsNotNone(first)
        self.assertEqual(key_obj.last_used_at, first)  # dentro del minuto: sin escritura
        ApiKey.objects.filter(pk=key_obj.pk).update(last_used_at=first - _timedelta(minutes=2))
        self.get(key)
        key_obj.refresh_from_db()
        self.assertGreater(key_obj.last_used_at, first - _timedelta(minutes=1))

    def test_r7_no_se_guarda_la_clave_en_texto(self):
        stored = ApiKey.objects.get(pk=self.api_key_obj.pk)

        self.assertNotIn(self.api_key.partition(".")[2], stored.hashed_key)
        self.assertTrue(stored.hashed_key.startswith("sha512$$"))

    def test_tabla_con_tier_por_defecto_en_la_base_y_check(self):
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO products_apikey (id, prefix, hashed_key, created, name, revoked) "
                           "VALUES ('p.h', 'p', 'h', now(), 'sql', false)")
        self.assertEqual(ApiKey.objects.get(pk="p.h").tier, "external")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ApiKey.objects.filter(pk="p.h").update(tier="otro")

    @override_settings(PIPELINE_SECRET="s3creto")
    def test_e8_endpoint_interno_no_acepta_la_api_key_ni_la_necesita(self):
        run = ScrapeRun.objects.create(started_at=LAST_SCRAPE, status="ok")
        url = reverse("scrape-run-close", args=[run.pk])
        client = APIClient()

        sin_secreto = client.post(url, HTTP_X_API_KEY=self.api_key)
        con_secreto = client.post(url, HTTP_X_PIPELINE_SECRET="s3creto")

        self.assertEqual(sin_secreto.status_code, 403)  # la API key no da acceso interno
        self.assertNotEqual(con_secreto.status_code, 401)  # el secreto propio sigue valiendo sin API key

    def test_r4_endpoints_de_jwt_auth_no_piden_api_key(self):
        response = APIClient().post("/api/v1/auth/user/register/", {})

        self.assertEqual(response.status_code, 400)  # validación del registro, no el 401 de la API key
