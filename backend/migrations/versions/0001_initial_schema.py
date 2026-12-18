"""Initial complete schema for the parking fine management platform."""
from alembic import op
from app.main import Base
revision = '0001_initial_schema'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    # Uses the application's declarative metadata so the initial migration and
    # ORM definitions remain aligned. Review schema changes before production use.
    Base.metadata.create_all(bind=op.get_bind())

def downgrade():
    Base.metadata.drop_all(bind=op.get_bind())
