"""Slug de Company, Brand y Category en PostgreSQL (spec catalogo-acceso-y-taxonomia: R3–R6, D2).

Airflow inserta con SQL crudo solo `name`, así que el slug no puede calcularse en Python:
- `products_slugify(text)`: aplica R3 (minúsculas, sin tildes, solo a-z0-9 y guiones). Sin la extensión
  `unaccent` (crear extensiones exige superusuario): usa `translate()`.
- `products_set_slug()`: trigger BEFORE INSERT OR UPDATE OF name, slug. Solo actúa si `slug` viene NULL o vacío
  (R5), así que renombrar no cambia un slug existente (R6). Ante choque agrega `-2`, `-3`… (R4).
- Backfill: recorre las filas sin slug en orden de `id` y deja que el trigger las complete (R4, idempotente).
"""

from django.db import migrations

TABLES = ("products_company", "products_brand", "products_category")

# Pares letra con tilde → letra sin tilde. Se mapea a mayúscula/minúscula ASCII y luego `lower()`, que con ASCII
# funciona igual en cualquier collation.
_ACCENTED = "ÁÀÄÂÃÅáàäâãåÉÈËÊéèëêÍÌÏÎíìïîÓÒÖÔÕóòöôõÚÙÜÛúùüûÑñÇç"
_PLAIN = "AAAAAAaaaaaaEEEEeeeeIIIIiiiiOOOOOoooooUUUUuuuuNnCc"
assert len(_ACCENTED) == len(_PLAIN)

CREATE_FUNCTIONS = f"""
CREATE OR REPLACE FUNCTION products_slugify(txt text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    SELECT COALESCE(
        NULLIF(
            trim(BOTH '-' FROM regexp_replace(lower(translate(txt, '{_ACCENTED}', '{_PLAIN}')), '[^a-z0-9]+', '-', 'g')),
            ''
        ),
        'sin-nombre'
    )
$$;

CREATE OR REPLACE FUNCTION products_set_slug() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    base text;
    candidate text;
    n integer := 1;
    taken boolean;
BEGIN
    IF NEW.slug IS NOT NULL AND NEW.slug <> '' THEN
        RETURN NEW;
    END IF;
    base := products_slugify(NEW.name);
    candidate := base;
    LOOP
        EXECUTE format(
            'SELECT EXISTS (SELECT 1 FROM %I.%I WHERE slug = $1 AND id IS DISTINCT FROM $2)',
            TG_TABLE_SCHEMA, TG_TABLE_NAME
        ) INTO taken USING candidate, NEW.id;
        EXIT WHEN NOT taken;
        n := n + 1;
        candidate := base || '-' || n;
    END LOOP;
    NEW.slug := candidate;
    RETURN NEW;
END
$$;
"""

CREATE_TRIGGERS = "\n".join(
    f"""
CREATE TRIGGER {table}_set_slug
    BEFORE INSERT OR UPDATE OF name, slug ON {table}
    FOR EACH ROW EXECUTE FUNCTION products_set_slug();
"""
    for table in TABLES
)

# Una fila a la vez, en orden de id, para que el sufijo de los choques sea determinista (R4).
BACKFILL = "\n".join(
    f"""
DO $$
DECLARE r record;
BEGIN
    FOR r IN SELECT id FROM {table} WHERE slug IS NULL OR slug = '' ORDER BY id LOOP
        UPDATE {table} SET slug = NULL WHERE id = r.id;
    END LOOP;
END
$$;
"""
    for table in TABLES
)

DROP_ALL = "\n".join(f"DROP TRIGGER IF EXISTS {table}_set_slug ON {table};" for table in TABLES) + """
DROP FUNCTION IF EXISTS products_set_slug();
DROP FUNCTION IF EXISTS products_slugify(text);
"""


class Migration(migrations.Migration):

    dependencies = [
        ("products", "0002_taxonomia_slug"),
    ]

    operations = [
        migrations.RunSQL(
            sql=CREATE_FUNCTIONS + CREATE_TRIGGERS + BACKFILL,
            # Hacia atrás solo quita trigger y funciones; los slugs se borran al revertir 0002 (B6).
            reverse_sql=DROP_ALL,
        ),
    ]
