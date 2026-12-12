from alembic import context

from eifounder import models  # noqa: F401 - registers all models
from eifounder.builder import models as builder_models  # noqa: F401
from eifounder.db import Base, engine
from eifounder.founder import models as founder_models  # noqa: F401
from eifounder.research import models as research_models  # noqa: F401

if context.is_offline_mode():
    context.configure(
        url=engine.url,
        target_metadata=Base.metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
