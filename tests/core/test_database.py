from sqlalchemy.exc import DBAPIError

from app.core.database import create_engine


def test_query_error_does_not_expose_parameters():
    engine = create_engine("postgresql+asyncpg://host/db")

    error = DBAPIError.instance(
        "SELECT :keyword",
        {"keyword": "01012345678"},
        Exception("query failed"),
        Exception,
        hide_parameters=engine.sync_engine.hide_parameters,
    )

    assert "query failed" in str(error)
    assert "01012345678" not in str(error)
