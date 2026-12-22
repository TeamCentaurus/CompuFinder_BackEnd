# BE-076: `pg_restore` corre con `search_path` vacío y la función de la 0004 nombraba `unaccent` sin esquema, así que
# la restauración se cortaba al crear `products_product_name_trgm`. El resultado de la función no cambia (mismo
# diccionario), por eso el índice no se reconstruye.

from django.db import migrations

_FUNCION = """
CREATE OR REPLACE FUNCTION public.products_unaccent(text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
AS $$ SELECT {cuerpo} $$;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0013_productgroup_name'),
    ]

    operations = [
        migrations.RunSQL(
            sql=_FUNCION.format(cuerpo="public.unaccent('public.unaccent'::regdictionary, $1)"),
            reverse_sql=_FUNCION.format(cuerpo="unaccent('unaccent'::regdictionary, $1)"),
        ),
    ]
