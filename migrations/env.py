from alembic import context
from sqlalchemy import create_engine

from procurex.config import Settings
from procurex.db import EVAL_SCHEMA, SCHEMA, Base


def include_name(name, type_, parent_names):
    return name in (SCHEMA, EVAL_SCHEMA) if type_ == "schema" else True


engine = create_engine(Settings().owner_database_url)
with engine.connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_schemas=True,
        include_name=include_name,
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
