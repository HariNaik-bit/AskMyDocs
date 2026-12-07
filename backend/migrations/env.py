from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.database import postgres_url
from app.models import Base

url = context.config.attributes.get("url")
if url is None and context.config.attributes.get("connection") is None:
    url = postgres_url(Settings().database_url)
options = {"target_metadata": Base.metadata}

if context.is_offline_mode():
    context.configure(url=url, literal_binds=True, **options)
    with context.begin_transaction():
        context.run_migrations()
else:
    def run_migrations(connection):
        context.configure(connection=connection, **options)
        with context.begin_transaction():
            context.run_migrations()

    supplied_connection = context.config.attributes.get("connection")
    if supplied_connection is not None:
        run_migrations(supplied_connection)
    else:
        engine = create_engine(url, poolclass=NullPool, hide_parameters=True,
                               connect_args={"connect_timeout": 5})
        try:
            with engine.connect() as connection:
                run_migrations(connection)
        finally:
            engine.dispose()
