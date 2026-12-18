"""Experimental PostgreSQL client for Arrow-native transfers."""

import os
from typing import TYPE_CHECKING, Sequence
from urllib.parse import urlencode

import pandas as pd
import pyarrow as pa
from adbc_driver_manager.dbapi import Connection
from adbc_driver_postgresql import StatementOptions, dbapi
from tentaclio.clients import base_client, decorators

from .postgres_client import PostgresClient

if TYPE_CHECKING:
    import polars as pl


class PostgresADBCClient(base_client.BaseClient["PostgresADBCClient"]):
    """Run each statement in autocommit mode on one PostgreSQL connection."""

    allowed_schemes = ["postgresql"]
    conn: Connection

    def _connect(self) -> Connection:
        url = self.url
        application_name = os.getenv(PostgresClient.TENTACLIO__PG_APPLICATION_NAME)
        if application_name:
            query = {**(url.query or {}), "application_name": application_name}
            url = url.copy(query=urlencode(query))

        # libpq treats '+' literally, unlike Tentaclio's form-encoded query parser, so replace '+'
        # url-encoded space ('%20') in the query string:
        uri, separator, query_string = url.url.partition("?")
        uri += separator + query_string.replace("+", "%20")
        return dbapi.connect(uri, autocommit=True)

    @decorators.check_conn
    def execute(self, sql_query: str, parameters: Sequence[object] | None = None) -> None:
        with self.conn.cursor(adbc_stmt_kwargs={StatementOptions.USE_COPY.value: "false"}) as cur:
            cur.execute(sql_query, parameters)

    @decorators.check_conn
    def query(self, sql_query: str, parameters: Sequence[object] | None = None) -> list[tuple]:
        # PostgreSQL cannot wrap arbitrary statements (e.g. SHOW) in COPY.
        with self.conn.cursor(adbc_stmt_kwargs={StatementOptions.USE_COPY.value: "false"}) as cur:
            cur.execute(sql_query, parameters)
            return cur.fetchall()

    @decorators.check_conn
    def get_arrow(self, sql_query: str, params: Sequence[object] | None = None) -> pa.Table:
        with self.conn.cursor() as cursor:
            cursor.execute(sql_query, params)
            return cursor.fetch_arrow_table()

    @decorators.check_conn
    def get_df(self, sql_query: str, params: Sequence[object] | None = None) -> pd.DataFrame:
        with self.conn.cursor() as cursor:
            cursor.execute(sql_query, params)
            return cursor.fetch_df()

    @decorators.check_conn
    def get_pl(self, sql_query: str, params: Sequence[object] | None = None) -> "pl.DataFrame":
        with self.conn.cursor() as cursor:
            cursor.execute(sql_query, params)
            return cursor.fetch_polars()

    @decorators.check_conn
    def dump_arrow(self, table: pa.Table, dest_table: str) -> None:
        with self.conn.cursor() as cursor:
            cursor.adbc_ingest(dest_table, table, mode="append")

    def dump_df(self, df: pd.DataFrame, dest_table: str) -> None:
        self.dump_arrow(pa.Table.from_pandas(df, preserve_index=False), dest_table)

    def dump_pl(self, df: "pl.DataFrame", dest_table: str) -> None:
        self.dump_arrow(df.to_arrow(), dest_table)
