import sys

import pytest
import tentaclio

from tentaclio_postgres.clients import postgres_client


@pytest.mark.parametrize("options", [{}, {"backend": "sqlalchemy"}])
def test_sqlalchemy_backend(options):
    client = tentaclio.db("postgresql://localhost/db", **options)
    assert isinstance(client, postgres_client.PostgresClient)


def test_unknown_backend():
    with pytest.raises(ValueError, match="Unsupported PostgreSQL backend"):
        tentaclio.db("postgresql://localhost/db", backend="unknown")


def test_missing_adbc_extra(monkeypatch):
    monkeypatch.delitem(
        sys.modules, "tentaclio_postgres.clients.postgres_adbc_client", raising=False
    )
    monkeypatch.setitem(sys.modules, "adbc_driver_postgresql", None)
    with pytest.raises(ModuleNotFoundError, match=r"tentaclio-postgres\[adbc\]"):
        tentaclio.db("postgresql://localhost/db", backend="adbc")


class TestPostgresClient:
    @pytest.mark.parametrize("url", ["file:///test.file", "ftp://:@localhost", "s3://:@s3"])
    def test_invalid_scheme(self, url):
        with pytest.raises(ValueError):
            postgres_client.PostgresClient(url)

    @pytest.mark.parametrize(
        "url, username, password, hostname, port, database, query",
        [
            ("postgresql://:@localhost", "", "", "localhost", None, "", None),
            ("postgresql://login:pass@localhost", "login", "pass", "localhost", None, "", None),
            ("postgresql://:@localhost:5432", "", "", "localhost", 5432, "", None),
            (
                "postgresql://:@localhost:5432/database",
                "",
                "",
                "localhost",
                5432,
                "database",
                None,
            ),
            ("postgresql://localhost?limit=3", None, None, "localhost", None, "", {"limit": "3"}),
        ],
    )
    def test_parsing_postgres_url(self, url, username, password, hostname, port, database, query):
        client = postgres_client.PostgresClient(url)

        assert client.drivername == "postgresql"
        assert client.host == hostname
        assert client.username == username
        assert client.password == password
        assert client.port == port
        assert client.database == database
        assert client.url_query == query

    @pytest.mark.parametrize(
        "env_value, expected",
        (
            ("test", {"application_name": "test"}),
            ("", None),
        ),
    )
    def test_add_application_name_from_env(self, mocker, env_value, expected):
        mocked_os = mocker.patch("tentaclio_postgres.clients.postgres_client.os")
        mocked_os.getenv.return_value = env_value
        client = postgres_client.PostgresClient("postgresql://hostname/db")
        assert client.url_query == expected
