from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

import psycopg2

_KEYWORD = re.compile(r"""([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:'([^']*)'|"([^"]*)"|(\S+))""")


class CatalogError(Exception):
    """The load did not change the live schema."""


@dataclass(frozen=True)
class DatabaseTarget:
    host: str
    port: str
    dbname: str
    user: str

    def __str__(self) -> str:
        return f'host={self.host} port={self.port} dbname={self.dbname} user={self.user}'


def describe_database(database_url: str) -> DatabaseTarget:
    if '://' in database_url:
        return _describe_url(database_url)
    return _describe_keywords(database_url)


def redact(message: str, database_url: str) -> str:
    if database_url and database_url in message:
        message = message.replace(database_url, str(describe_database(database_url)))
    password = _password(database_url)
    if password:
        message = message.replace(password, '***')
    return message


def connect(database_url: str):
    try:
        connection = psycopg2.connect(database_url)
    except psycopg2.Error as exc:
        target = _describe_safely(database_url)
        detail = redact(str(exc), database_url)
        raise CatalogError(f'Could not connect to {target}: {detail}') from exc
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute('SET statement_timeout = 0')
            cursor.execute('SET idle_in_transaction_session_timeout = 0')
    except psycopg2.Error:
        connection.close()
        raise
    connection.autocommit = False
    return connection


def connect_readonly(database_url: str):
    """Connect for SELECT only. The session rejects writes even when the role owns the tables."""
    connection = connect(database_url)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute('SET default_transaction_read_only = on')
    except psycopg2.Error:
        connection.close()
        raise
    connection.autocommit = False
    return connection


def _describe_safely(database_url: str) -> str:
    try:
        return str(describe_database(database_url))
    except CatalogError:
        return 'the database given on the command line'


def _describe_url(database_url: str) -> DatabaseTarget:
    parsed = urlparse(database_url)
    if parsed.scheme not in {'postgres', 'postgresql'}:
        raise CatalogError('Database URL must start with postgres:// or postgresql://.')
    dbname = unquote(parsed.path.lstrip('/'))
    if not dbname:
        raise CatalogError('Database URL is missing a database name.')
    return DatabaseTarget(
        host=parsed.hostname or 'local-socket',
        port=str(parsed.port or 5432),
        dbname=dbname,
        user=unquote(parsed.username) if parsed.username else '',
    )


def _describe_keywords(database_url: str) -> DatabaseTarget:
    values: dict[str, str] = {}
    for match in _KEYWORD.finditer(database_url):
        raw = match.group(2)
        if raw is None:
            raw = match.group(3)
        if raw is None:
            raw = match.group(4)
        values[match.group(1).lower()] = raw or ''
    dbname = values.get('dbname', '')
    if not dbname:
        raise CatalogError('Database connection string is missing dbname.')
    return DatabaseTarget(
        host=values.get('host') or 'local-socket',
        port=values.get('port') or '5432',
        dbname=dbname,
        user=values.get('user', ''),
    )


def _password(database_url: str) -> str:
    if '://' in database_url:
        parsed = urlparse(database_url)
        return unquote(parsed.password) if parsed.password else ''
    for match in _KEYWORD.finditer(database_url):
        if match.group(1).lower() != 'password':
            continue
        raw = match.group(2)
        if raw is None:
            raw = match.group(3)
        if raw is None:
            raw = match.group(4)
        return raw or ''
    return ''
