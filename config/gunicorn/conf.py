import os

name = 'docker_django'
loglevel = 'info'
errorlog = '-'
accesslog = '-'


bind = "0.0.0.0:8000"

# Ajustables por entorno. `django-internal` (cierre del pipeline, carga-scraper D2) usa 1 worker y un timeout largo;
# el servicio público `django` conserva el default de 30 s.
timeout = int(os.environ.get('GUNICORN_TIMEOUT', 30))
workers = int(os.environ.get('GUNICORN_WORKERS', 4))  # Adjust based on your server's resources
worker_connections = 1000
threads = 4

# BE-076: gunicorn 27 abre por defecto un socket de control en $HOME/.gunicorn y el usuario de la imagen no tiene home
# (error en cada arranque). No se usa `gunicornc`, así que se desactiva.
control_socket_disable = True

# certfile = "/etc/letsencrypt/live/your_domain.com/fullchain.pem"
# keyfile = "/etc/letsencrypt/live/your_domain.com/privkey.pem"