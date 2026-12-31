from app.schemas.common import CamelModel


class CleanupResult(CamelModel):
    deleted_count: int
