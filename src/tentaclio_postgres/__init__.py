"""This package implements the tentaclio postgres client"""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _version

from tentaclio import *  # noqa
from tentaclio.databases.db_registry import Db
from tentaclio.urls import URL

from .clients.postgres_client import PostgresClient
from .streams.postgres_handler import PostgresURLHandler

try:
    __version__ = _version("tentaclio-postgres")
except PackageNotFoundError:
    __version__ = "0.0.0"


def postgres_factory(url: URL, *, backend: str = "sqlalchemy", **kwargs) -> Db:
    if backend == "sqlalchemy":
        return PostgresClient(url, **kwargs)
    if backend == "adbc":
        try:
            from .clients.postgres_adbc_client import PostgresADBCClient
        except ModuleNotFoundError as exc:
            if exc.name not in {"adbc_driver_postgresql", "adbc_driver_manager", "pyarrow"}:
                raise
            raise ModuleNotFoundError(
                'Install the ADBC backend with `pip install "tentaclio-postgres[adbc]"`.'
            ) from exc
        return PostgresADBCClient(url, **kwargs)
    raise ValueError(f"Unsupported PostgreSQL backend: {backend!r}")


DB_REGISTRY.register("postgresql", postgres_factory)

# postgres handler
STREAM_HANDLER_REGISTRY.register("postgresql", PostgresURLHandler())  # type: ignore
