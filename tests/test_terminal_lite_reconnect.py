from __future__ import annotations

import threading
import unittest
from contextlib import contextmanager
from unittest import mock

import psycopg

from trade_platform import terminal_lite_v1 as lite
from trade_platform.persistence import PersistenceError


class _Connection:
    def __init__(self, *, alive: bool = True) -> None:
        self.alive = alive
        self.closed = False
        self.pings = 0

    @contextmanager
    def transaction(self):
        yield self

    def execute(self, statement: str):
        if not self.alive:
            raise psycopg.OperationalError("server closed the connection unexpectedly")
        self.pings += 1

    def close(self) -> None:
        self.closed = True


def _database(connection: _Connection) -> lite._LiteDatabase:
    database = lite._LiteDatabase.__new__(lite._LiteDatabase)
    database.dsn = "postgresql://lite_reader@example.invalid/trade_terminal_lite"
    database.connection = connection
    database._reconnect_lock = threading.Lock()
    return database


class LiteReconnectTests(unittest.TestCase):
    def test_live_connection_is_kept(self) -> None:
        connection = _Connection()
        database = _database(connection)
        with mock.patch.object(psycopg, "connect") as connect:
            database._ensure_live()
        connect.assert_not_called()
        self.assertIs(database.connection, connection)
        self.assertEqual(connection.pings, 1)

    def test_dropped_session_is_replaced_after_full_reader_checks(self) -> None:
        dead, fresh = _Connection(alive=False), _Connection()
        database = _database(dead)
        with mock.patch.object(psycopg, "connect", return_value=fresh) as connect, \
                mock.patch.object(lite, "_assert_lite_session") as checks:
            database._ensure_live()
        connect.assert_called_once()
        checks.assert_called_once_with(fresh)
        self.assertIs(database.connection, fresh)
        self.assertTrue(dead.closed)

    def test_replacement_that_is_not_the_select_only_reader_is_refused(self) -> None:
        dead, impostor = _Connection(alive=False), _Connection()
        database = _database(dead)
        with mock.patch.object(psycopg, "connect", return_value=impostor), \
                mock.patch.object(lite, "_assert_lite_session", side_effect=ValueError("lite_reader_must_be_select_only")), \
                self.assertRaises(PersistenceError):
            database._ensure_live()
        self.assertIs(database.connection, dead)

    def test_unreachable_server_fails_closed(self) -> None:
        database = _database(_Connection(alive=False))
        with mock.patch.object(psycopg, "connect", side_effect=psycopg.OperationalError("down")), \
                self.assertRaises(PersistenceError):
            database._ensure_live()


if __name__ == "__main__":
    unittest.main()
