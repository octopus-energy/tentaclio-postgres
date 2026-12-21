from uuid import uuid4

import pandas as pd
import pytest
import tentaclio

pytest.importorskip("adbc_driver_postgresql")


def test_adbc_query_string_spaces(postgres_url, monkeypatch):
    monkeypatch.delenv("TENTACLIO__PG_APPLICATION_NAME", raising=False)
    separator = "&" if "?" in postgres_url else "?"
    url = f"{postgres_url}{separator}options=-c+search_path%3Danalytics&application_name=A%2BB+C"
    with tentaclio.db(url, backend="adbc") as client:
        assert client.query("SHOW search_path") == [("analytics",)]
        assert client.query("SHOW application_name") == [("A+B C",)]


def test_adbc_queries(postgres_url, monkeypatch):
    monkeypatch.setenv("TENTACLIO__PG_APPLICATION_NAME", "ADBC test")
    with tentaclio.db(postgres_url, backend="adbc") as client:
        assert client.query("SHOW application_name") == [("ADBC test",)]
        client.execute("CREATE TEMP TABLE messages (message text)")
        client.execute("INSERT INTO messages VALUES ($1)", parameters=("O'Brien",))
        assert client.query(
            "SELECT * FROM messages WHERE message = $1", parameters=("O'Brien",)
        ) == [("O'Brien",)]
    with pytest.raises(ConnectionError):
        client.query("SELECT 1")


def test_adbc_round_trip(postgres_url):
    table = f"adbc_test_{uuid4().hex}"
    with tentaclio.db(postgres_url, backend="adbc") as client:
        client.execute(f"CREATE TABLE {table} (id bigint, label text)")
        try:
            df = pd.DataFrame({"id": [1, 2], "label": ["001", None]}, index=[4, 5])
            client.dump_df(df, table)
            query = f"SELECT * FROM {table} ORDER BY id"
            arrow = client.get_arrow(query)
            assert arrow.to_pydict() == {"id": [1, 2], "label": ["001", None]}
            client.dump_arrow(arrow, table)
            frame = client.get_pl(query + " LIMIT 1")
            assert frame.rows() == [(1, "001")]
            client.dump_pl(frame, table)
            result = client.get_df(f"SELECT * FROM {table} WHERE id = $1", params=(1,))
            assert result.to_dict("list") == {"id": [1] * 3, "label": ["001"] * 3}
        finally:
            client.execute(f"DROP TABLE {table}")
