"""Entrada ASGI multiempresa: solo la usa docker-compose.trv01.yml tras migrar.

Falla al importar sin TRV01_ACTIVATION=multi y al arrancar si la base no está en
la revisión candidata. No importar app.main en este proceso.
"""

from app.tenancy_candidate import create_candidate_app

app = create_candidate_app(deployment=True)
