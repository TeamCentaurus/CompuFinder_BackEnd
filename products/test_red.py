"""BE-003: red. Django solo lo alcanza el servidor de Next (BFF), así que no hay CORS para el navegador (B-71)."""
from django.conf import settings
from django.urls import reverse
from products.tests import PublicCatalogTestCase


class SinCorsTests(PublicCatalogTestCase):
    def test_b71_corsheaders_no_esta_instalado(self):
        self.assertNotIn("corsheaders", settings.INSTALLED_APPS)
        self.assertFalse([m for m in settings.MIDDLEWARE if "corsheaders" in m])

    def test_b71_no_hay_settings_cors(self):
        self.assertFalse([n for n in dir(settings) if n.startswith("CORS_")])

    def test_b71_respuesta_no_lleva_cabeceras_cors(self):
        resp = self.client.get(reverse("category-list"), HTTP_ORIGIN="http://localhost:5173")
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("Access-Control-Allow-Origin", resp)
        self.assertNotIn("Access-Control-Allow-Credentials", resp)
