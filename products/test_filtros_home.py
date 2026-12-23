"""
Spec specs/backend/filtros-home.md (BE-074; B-90 a B-92): filtros `price_verdict`, `price_drop_min_pct` y
`best_offer` de products-list.

`products_pricestats` es una vista materializada: para probar la fórmula con los mismos números que
`lib/price-verdict.test.ts`, las clases de abajo la cambian por una tabla con las mismas columnas (el DDL de
PostgreSQL es transaccional y se revierte al terminar la clase).
"""
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from products.models import PriceStats, Product, ProductGroup
from products.tests import LAST_SCRAPE, MonedaUsdTestCase, PriceStatsTestCase


class FakeStatsTestCase(PriceStatsTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        with connection.cursor() as cursor:
            cursor.execute('CREATE TABLE stats_copy AS TABLE products_pricestats WITH NO DATA')
            cursor.execute('DROP MATERIALIZED VIEW products_pricestats')
            cursor.execute('ALTER TABLE stats_copy RENAME TO products_pricestats')

    @classmethod
    def stats(cls, product, *, avg="100", low="80", high="120", days=30, currency="USD", change=None):
        suffix = currency.lower()
        PriceStats.objects.create(
            code=product, stats_currency=currency, price_days_90d=days, price_change_1d_pct=change,
            computed_at=timezone.now(),
            **{f"price_avg_90d_{suffix}": avg, f"price_min_90d_{suffix}": low, f"price_max_90d_{suffix}": high},
        )

    def offer(self, code, price="100.00", *, stats=None, **kwargs):
        product = self.product(code, price, **kwargs)
        if stats is not None:
            self.stats(product, **stats)
        return product

    def group(self, key):
        return ProductGroup.objects.create(mpn=key, brand=self.asus, category=self.gpu)

    def found(self, **params):
        return set(self.codes(self.list(**params)))


class PriceVerdictFilterTests(FakeStatsTestCase):
    """B-90."""

    def test_e1_cada_precio_cae_en_su_veredicto(self):
        for code, price in [("LOW", "95"), ("BEST", "80"), ("MID", "100"), ("HIGH", "105")]:
            self.offer(code, price, stats={})

        for verdict, code in [("low", "LOW"), ("best", "BEST"), ("mid", "MID"), ("high", "HIGH")]:
            with self.subTest(verdict):
                self.assertEqual(self.found(price_verdict=verdict), {code})

    def test_e1_mismos_numeros_que_price_verdict_ts(self):
        ref = dict(avg="3432", low="2999", high="3899", days=90)
        cheap = {**ref, "avg": "3050"}
        cases = [  # (code, precio, estadísticas, veredicto): E1–E6f y B4 de componentes-precio
            ("E1", "2999", ref, "best"), ("E2", "3199", ref, "low"), ("E3", "3260", ref, "low"),
            ("E4", "3280", ref, "mid"), ("E5", "3470", ref, "mid"), ("E6", "3580", ref, "mid"),
            ("E6b", "3590", ref, "high"), ("E6c", "3899", ref, "high"), ("E6d", "3150", cheap, "mid"),
            ("E6e", "3300", cheap, "high"), ("E6f", "2999", cheap, "best"), ("B4", "2900", ref, "best"),
        ]
        for code, price, stats, _ in cases:
            self.offer(code, price, stats=stats)

        for verdict in ("best", "low", "mid", "high"):
            with self.subTest(verdict):
                self.assertEqual(self.found(price_verdict=verdict), {c[0] for c in cases if c[3] == verdict})

    def test_e2_varios_valores_son_or_y_count_los_suma(self):
        for code, price in [("LOW", "95"), ("BEST", "80"), ("MID", "100")]:
            self.offer(code, price, stats={})

        response = self.list(price_verdict="low,best")

        self.assertEqual(set(self.codes(response)), {"LOW", "BEST"})
        self.assertEqual(response.data["count"], 2)

    def test_b1_la_mitad_se_redondea_lejos_de_cero(self):
        wide = dict(avg="1000", low="800", high="1200")
        self.offer("M45", "955", stats=wide)  # -4,5 -> -5
        self.offer("M44", "956", stats=wide)  # -4,4 -> -4
        self.offer("P45", "1045", stats=wide)  # +4,5 -> +5

        self.assertEqual(self.found(price_verdict="low"), {"M45"})
        self.assertEqual(self.found(price_verdict="mid"), {"M44"})
        self.assertEqual(self.found(price_verdict="high"), {"P45"})

    def test_b2_sin_base_para_opinar_es_none(self):
        self.offer("SIX", "80", stats={"days": 6})
        self.offer("FLAT", "80", stats={"low": "80", "high": "80", "avg": "80"})
        self.offer("AVG0", "80", stats={"avg": "0"})
        self.offer("NOSTATS", "80")
        self.offer("STALE", "80", stats={}, seen=LAST_SCRAPE.replace(day=18))
        self.offer("SEVEN", "80", stats={"days": 7})

        self.assertEqual(self.found(price_verdict="none", include_stale="true"),
                         {"SIX", "FLAT", "AVG0", "NOSTATS", "STALE"})
        self.assertEqual(self.found(price_verdict="best", include_stale="true"), {"SEVEN"})

    def test_b3_valor_invalido_da_400(self):
        for value in ("barato", "", "low,", "low,barato"):
            with self.subTest(value):
                response = self.list(price_verdict=value)
                self.assertEqual(response.status_code, 400)
                self.assertIn("price_verdict", response.data)


class PriceVerdictSolesTests(MonedaUsdTestCase):
    """B-90 con la vista real."""

    def test_e3_tienda_en_soles_usa_price_pen(self):
        # En US$ el precio de hoy sería el máximo; en soles (la moneda de la tienda) es el mínimo.
        product = self.offer("CGS1", self.cgs, "300.00", "900.00", source="fx", fx_rate="3.0000",
                             fx_date=LAST_SCRAPE.date())
        self.history(product, *[(day, "270.00", "1000.00") for day in range(13, 20)], (20, "300.00", "900.00"))
        self.refresh()

        self.assertEqual(self.codes(self.list(price_verdict="best")), ["CGS1"])


class PriceDropMinPctFilterTests(FakeStatsTestCase):
    """B-91."""

    def setUp(self):
        super().setUp()
        for code, change in [("D06", "-0.60"), ("D3", "-3.00"), ("D8", "-8.00"), ("UP", "5.00"), ("NEW", None)]:
            self.offer(code, stats={"change": change})

    def test_e4_deja_las_bajas_de_ese_porcentaje_o_mas(self):
        self.assertEqual(self.found(price_drop_min_pct="3"), {"D3", "D8"})

    def test_r3_limites_y_oferta_no_vigente(self):
        self.offer("OLD", stats={"change": "-50"}, seen=LAST_SCRAPE.replace(day=18))

        self.assertEqual(self.found(price_drop_min_pct="0.5", include_stale="true"), {"D06", "D3", "D8"})
        self.assertEqual(self.found(price_drop_min_pct="100"), set())

    def test_b3_valor_invalido_da_400(self):
        for value in ("abc", "0", "0.49", "100.01", "3.125", "-3"):
            with self.subTest(value):
                response = self.list(price_drop_min_pct=value)
                self.assertEqual(response.status_code, 400)
                self.assertIn("price_drop_min_pct", response.data)


class BestOfferFilterTests(FakeStatsTestCase):
    """B-92."""

    def test_e5_la_mas_barata_con_stock_del_grupo(self):
        group = self.group("G1")
        for code, price, stock in [("A100", "100", 0), ("B110", "110", 3), ("C120", "120", 3)]:
            self.offer(code, price, stock=stock)
        Product.objects.update(group=group)
        self.offer("SOLO", "500")

        self.assertEqual(self.found(best_offer="true"), {"B110", "SOLO"})
        self.assertEqual(self.found(best_offer="false"), {"A100", "C120"})

    def test_e6_r5_no_entra_el_grupo_por_una_tienda_mas_cara(self):
        group = self.group("G1")
        self.offer("CHEAP", "105", stats={})  # high
        self.offer("PRICEY", "110", stats={"avg": "130", "high": "150"})  # low
        Product.objects.update(group=group)

        self.assertEqual(self.found(best_offer="true", price_verdict="low"), set())
        self.assertEqual(self.found(best_offer="true", exclude="CHEAP"), set())

    def test_b4_empate_gana_el_menor_code(self):
        group = self.group("G1")
        self.offer("Z1", "100", company=self.store_b)
        self.offer("A1", "100")
        Product.objects.update(group=group)

        self.assertEqual(self.found(best_offer="true"), {"A1"})

    def test_b5_b6_sin_stock_o_stock_nulo_no_entra(self):
        group = self.group("G1")
        self.offer("Z0", "100", stock=0)
        self.offer("ZNULL", "90", stock=None)
        Product.objects.update(group=group)
        self.offer("LONE0", stock=0)
        self.offer("LONENULL", stock=None)

        self.assertEqual(self.found(best_offer="true"), set())

    def test_r4_la_no_vigente_no_compite(self):
        group = self.group("G1")
        self.offer("OLD", "50", seen=LAST_SCRAPE.replace(day=18))
        self.offer("NOW", "100")
        Product.objects.update(group=group)

        self.assertEqual(self.found(best_offer="true", include_stale="true"), {"NOW"})

    def test_b3_valor_invalido_da_400(self):
        self.assertEqual(self.list(best_offer="talvez").status_code, 400)


class HomeQueriesTests(FakeStatsTestCase):
    PARAMS = dict(price_drop_min_pct="3", best_offer="true", price_verdict="best,low,mid,none",
                  ordering="-price_drop", limit=24)

    def add(self, first, last):
        for i in range(first, last):
            self.offer(f"P{i:02}", "95", stats={"change": "-4"})

    def count_queries(self, expected):
        with CaptureQueriesContext(connection) as context:
            response = self.list(**self.PARAMS)
        self.assertEqual(len(self.codes(response)), expected)
        return len(context)

    def test_e7_consultas_constantes_con_los_tres_filtros(self):
        self.add(0, 2)
        self.count_queries(2)  # la primera registra el uso de la API key
        few = self.count_queries(2)
        self.add(2, 24)

        self.assertEqual(self.count_queries(24), few)
