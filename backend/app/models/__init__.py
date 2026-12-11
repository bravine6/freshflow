"""Import every model module so Base.metadata is complete for Alembic autogenerate and
for `Base.metadata.create_all()` in tests. Order mirrors the six ERDs in Step 6 S5."""
from app.models.base import Base  # noqa: F401
from app.models import identity  # noqa: F401,E402
from app.models import retailer_masters  # noqa: F401,E402
from app.models import stock  # noqa: F401,E402
from app.models import commitments  # noqa: F401,E402
from app.models import observations_forecasting  # noqa: F401,E402
from app.models import purchasing_audit  # noqa: F401,E402

__all__ = [
    "Base",
    "identity",
    "retailer_masters",
    "stock",
    "commitments",
    "observations_forecasting",
    "purchasing_audit",
]
