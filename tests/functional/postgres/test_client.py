import io

import pandas as pd
import pytest
import sqlalchemy as sqla
from psycopg.errors import InvalidTextRepresentation

from tentaclio_postgres import PostgresClient

TEST_TABLE_NAME = "test_table"
TEST_COLUMNS = ["column_int", "column_str", "column_float"]
TEST_VALUES = [1, "test_1", 123.456]


def _client(db_client):
    test_meta = sqla.MetaData()
    sqla.Table(
        # Meta
        TEST_TABLE_NAME,
        test_meta,
        # Columns
        sqla.Column(TEST_COLUMNS[0], sqla.Integer),
        sqla.Column(TEST_COLUMNS[1], sqla.String(256)),
        sqla.Column(TEST_COLUMNS[2], sqla.Float),
    )
    db_client.set_schema(test_meta)
    # Commit the schema creation so other connections can see the table
    db_client.conn.commit()
    yield db_client
    db_client.delete_schema(test_meta)
    db_client.conn.commit()


@pytest.fixture
def fixture_client(db_client):
    yield from _client(db_client)


@pytest.fixture
def fixture_df():
    df = pd.DataFrame(data=[TEST_VALUES], columns=TEST_COLUMNS)
    return df


@pytest.fixture
def fixture_client_app_name(db_client_application_name):
    yield from _client(db_client_application_name)


class TestPostgresClient:
    def test_parameterised_execute_and_query(self, fixture_client):
        value = "O'Brien"
        fixture_client.execute(
            f"INSERT INTO {TEST_TABLE_NAME} (column_str) VALUES (:value)",
            parameters={"value": value},
        )
        result = fixture_client.query(
            f"SELECT column_str FROM {TEST_TABLE_NAME} "
            "WHERE CAST(:id AS integer) IS NULL OR column_int = :id",
            parameters={"id": None},
        )

        assert result.scalar_one() == value

    @pytest.mark.parametrize("ids, expected", [([1, 3], [1, 3]), ([], [])])
    def test_list_parameters(self, fixture_client, ids, expected):
        sql = "SELECT i FROM generate_series(1, 3) AS i WHERE i = ANY(:ids) ORDER BY i"
        result = fixture_client.query(sql, parameters={"ids": ids})
        assert result.scalars().all() == expected

        df = fixture_client.get_df(
            "SELECT i FROM generate_series(1, 3) AS i WHERE i = ANY(%(ids)s) ORDER BY i",
            params={"ids": ids},
        )
        assert df["i"].tolist() == expected

    def test_polars_list_parameter(self, fixture_client):
        df = fixture_client.get_pl(
            "SELECT i FROM generate_series(1, 3) AS i WHERE i = ANY(:ids) ORDER BY i",
            execute_options={"parameters": {"ids": [1, 3]}},
        )

        assert df["i"].to_list() == [1, 3]

    def test_copy_uses_client_encoding(self, postgres_url):
        client = PostgresClient(postgres_url, connect_args={"client_encoding": "LATIN1"})
        with client:
            df = client.get_df_unsafe(
                "SELECT current_setting('client_encoding') AS encoding, 'caf\u00e9' AS name"
            )

        assert df["encoding"].tolist() == ["LATIN1"]
        assert df["name"].tolist() == ["caf\u00e9"]

    def test_copy_streams_csv_across_record_boundaries(self, fixture_client):
        class ChunkedReader(io.StringIO):
            def read(self, size: int | None = -1) -> str:
                assert size is not None and size > 0
                return super().read(min(size, 7))

        expected = pd.DataFrame(
            [[1, 'caf\u00e9, "quoted"\nnext line', 1.5], [2, "second", 2.5]],
            columns=TEST_COLUMNS,
        )
        reader = ChunkedReader(expected.to_csv(index=False))
        fixture_client.dump_csv(reader, TEST_COLUMNS, TEST_TABLE_NAME)
        actual = fixture_client.get_df_unsafe(
            f"SELECT * FROM {TEST_TABLE_NAME} ORDER BY column_int"
        )

        pd.testing.assert_frame_equal(actual, expected)

    def test_failed_copy_rolls_back_and_allows_retry(self, fixture_client, fixture_df):
        reader = io.StringIO(",".join(TEST_COLUMNS) + "\n2,valid,1.5\ninvalid,bad,2.5\n")
        with pytest.raises(InvalidTextRepresentation):
            fixture_client.dump_csv(reader, TEST_COLUMNS, TEST_TABLE_NAME)

        fixture_client.dump_df(fixture_df, TEST_TABLE_NAME)
        actual = fixture_client.get_df(f"SELECT * FROM {TEST_TABLE_NAME}")
        pd.testing.assert_frame_equal(actual, fixture_df)

    def test_executing_and_querying_sql(self, fixture_client):
        sql_insert = f"""INSERT INTO {TEST_TABLE_NAME} VALUES
                         ({TEST_VALUES[0]}, '{TEST_VALUES[1]}', {TEST_VALUES[2]});"""
        sql_query = f"SELECT * FROM {TEST_TABLE_NAME};"

        fixture_client.execute(sql_insert)
        result = fixture_client.query(sql_query)

        assert list(result.fetchone()) == TEST_VALUES

    def test_executing_and_querying_sql_app_name(self, fixture_client_app_name):
        """Sanity check for when setting the application name."""
        sql_insert = f"""INSERT INTO {TEST_TABLE_NAME} VALUES
                         ({TEST_VALUES[0]}, '{TEST_VALUES[1]}', {TEST_VALUES[2]});"""
        sql_query = f"SELECT * FROM {TEST_TABLE_NAME};"

        fixture_client_app_name.execute(sql_insert)
        result = fixture_client_app_name.query(sql_query)

        assert list(result.fetchone()) == TEST_VALUES

    def test_dumping_and_getting_df(self, fixture_client, fixture_df):
        fixture_client.dump_df(fixture_df, TEST_TABLE_NAME)
        retrieved_df = fixture_client.get_df(f"SELECT * FROM {TEST_TABLE_NAME};")

        assert retrieved_df.equals(fixture_df)

    def test_dumping_and_getting_df_unsafe(self, fixture_client, fixture_df):
        fixture_client.dump_df(fixture_df, TEST_TABLE_NAME)
        retrieved_df = fixture_client.get_df_unsafe(f"SELECT * FROM {TEST_TABLE_NAME};")

        assert retrieved_df.equals(fixture_df)
