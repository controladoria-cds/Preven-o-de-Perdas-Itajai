"""Espelho descartável do mês atual, vinculado a uma revisão do SQLite."""
from contextlib import suppress
from datetime import date
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from core import dumps


SCHEMA = 'cdmi.espelho'
FORMAT_VERSION = 13


def cache_path(database):
    return Path(database).with_suffix('.espelho.json')


def _valid_month(month):
    if not isinstance(month, str):
        return False
    try:
        return date.fromisoformat(f'{month}-01').isoformat()[:7] == month
    except ValueError:
        return False


def read_landing(database, revision, month):
    if not _valid_month(month):
        return None
    try:
        stored = json.loads(cache_path(database).read_text(encoding='utf-8'))
        if (
            stored['schema'] == SCHEMA
            and stored['version'] == FORMAT_VERSION
            and stored['month'] == month
            and stored['revision'] == json.loads(dumps(revision))
            and isinstance(stored['payload'], dict)
        ):
            return stored['payload']
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def save_landing(database, revision, month, payload):
    if not _valid_month(month) or not isinstance(payload, dict):
        return False

    path = cache_path(database)
    temporary = None
    try:
        document = {
            'schema': SCHEMA,
            'version': FORMAT_VERSION,
            'month': month,
            'revision': revision,
            'payload': payload,
        }
        with NamedTemporaryFile(
            mode='w', encoding='utf-8', dir=path.parent,
            prefix=path.name + '.', suffix='.tmp', delete=False,
        ) as file:
            temporary = Path(file.name)
            file.write(dumps(document))
        temporary.replace(path)
        return True
    except (OSError, TypeError, ValueError):
        return False
    finally:
        if temporary:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
