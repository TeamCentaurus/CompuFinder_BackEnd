import os

name = 'docker_django'
loglevel = 'debug'
errorlog = '-'
acceslog = '-'


bind = "0.0.0.0:8000"
module = "myproject.wsgi:application"

# Ajustables por entorno. `django-internal` (cierre del pipeline, carga-scraper D2) usa 1 worker y un timeout largo;
# el servicio público `django` conserva el default de 30 s.
timeout = int(os.environ.get('GUNICORN_TIMEOUT', 30))
workers = int(os.environ.get('GUNICORN_WORKERS', 4))  # Adjust based on your server's resources
worker_connections = 1000
threads = 4

# certfile = "/etc/letsencrypt/live/your_domain.com/fullchain.pem"
# keyfile = "/etc/letsencrypt/live/your_domain.com/privkey.pem"