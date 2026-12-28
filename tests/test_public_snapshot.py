"""Synthetic offline tests: no live bot, .env, Telegram API or real database."""
from __future__ import annotations

import ast
import asyncio
import contextlib
import importlib.util
import logging
import os
import pathlib
import sqlite3
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_config():
    name = '_onlypass_public_fixture_config'
    spec = importlib.util.spec_from_file_location(name, ROOT / 'config.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def compile_nodes(path, nodes, ns):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    selected = [n for n in ast.walk(tree) if getattr(n, 'name', None) in nodes and isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    assert len(selected) == len(nodes)
    future = ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0)
    module = ast.fix_missing_locations(ast.Module(body=[future, *selected], type_ignores=[]))
    exec(compile(module, str(path), 'exec'), ns)
    return tree


class PublicSnapshotTests(unittest.TestCase):
    def test_admin_default_and_parser_fail_closed(self):
        c = load_config()
        self.assertEqual(c.DEFAULT_ADMIN_IDS, ())
        for raw in (None, '', '  ', 'invalid', '101,invalid', '-101', '0', '101,', '999999999999999999999999'):
            with self.subTest(raw=raw):
                self.assertEqual(c._parse_admin_ids(raw), ())
        self.assertEqual(c._parse_admin_ids('101,202,101'), (101, 202))
        self.assertEqual(c.Settings(bot_token='example-token', db_path='fixture.sqlite').admin_ids, ())

    def test_settings_uses_only_synthetic_environment(self):
        c = load_config()
        with patch.object(c, '_load_dotenv', return_value={}), patch.dict(os.environ, {'BOT_TOKEN':'example-token'}, clear=True):
            self.assertEqual(c.load_settings().admin_ids, ())
        with patch.object(c, '_load_dotenv', return_value={}), patch.dict(os.environ, {'BOT_TOKEN':'example-token', 'ADMIN_IDS':'101,202'}, clear=True):
            self.assertEqual(c.load_settings().admin_ids, (101, 202))
        with patch.object(c, '_load_dotenv', return_value={}), patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                c.load_settings()

    def test_real_field_methods_use_whitelist_and_temporary_sqlite(self):
        p = ROOT / 'database' / 'database.py'
        ns = {'time': time, 'Any': object}
        parsed = compile_nodes(p, {'set_field','get_field'}, ns)
        candidates = [n.value for n in ast.walk(parsed) if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'create table' in n.value.casefold() and 'passwords_count' in n.value]
        self.assertEqual(len(candidates), 1)
        schema = candidates[0]
        self.assertNotRegex(schema.casefold(), r'\b(?:attach|detach|load_extension|readfile|writefile)\b')
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / 'fixture.sqlite'
            with sqlite3.connect(path) as con:
                con.executescript(schema)
                # The initial table literal predates the two runtime timestamp columns
                # used by the current set_field INSERT. Model the migrated schema in
                # this synthetic fixture only; no live migration or database access.
                columns = {row[1] for row in con.execute('PRAGMA table_info(users)')}
                timestamp_columns = {'first_seen_ts', 'last_seen_ts'}
                for column in sorted(timestamp_columns - columns):
                    con.execute(f'ALTER TABLE users ADD COLUMN {column} INTEGER')
            class Fixture:
                _lock = threading.RLock()
                @contextlib.contextmanager
                def _connect(self):
                    con = sqlite3.connect(path)
                    con.row_factory = sqlite3.Row
                    try:
                        yield con
                    finally:
                        con.close()
            x=Fixture()
            x.set_field=types.MethodType(ns['set_field'],x)
            x.get_field=types.MethodType(ns['get_field'],x)
            x.set_field(101,'passwords_count',4)
            self.assertEqual(x.get_field(101,'passwords_count'),4)
            self.assertIsNone(x.get_field(202,'passwords_count'))
            for field in ('arbitrary_field','passwords_count; DROP TABLE users'):
                with self.assertRaises(ValueError):
                    x.set_field(101,field,7)
                with self.assertRaises(ValueError):
                    x.get_field(101,field)
            self.assertEqual(x.get_field(101,'passwords_count'),4)

    def test_real_telemetry_helper_has_no_implicit_recipient(self):
        p = ROOT / 'core' / 'telemetry.py'
        c = load_config()
        recipients=[]
        configured=[]
        async def mock_send(bot, recipient, rich, fallback):
            recipients.append(recipient)
        ns={
            'get_db':lambda:types.SimpleNamespace(get_admin_settings=lambda:{}),
            'load_settings':lambda:types.SimpleNamespace(admin_ids=c._parse_admin_ids(','.join(map(str,configured)))),
            'mark':lambda *a,**k:'', 'e':lambda s:str(s), 'send_rich':mock_send,
            'logger':logging.getLogger('onlypass_fixture'), 'Any':object,
        }
        tree=ast.parse(p.read_text(encoding='utf-8'))
        labels=[n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='_SCREEN_LABELS' for t in n.targets)]
        self.assertEqual(len(labels),1)
        exec(compile(ast.fix_missing_locations(ast.Module(body=labels,type_ignores=[])),str(p),'exec'),ns)
        compile_nodes(p,{'_resolve_callback_screen','maybe_notify_admins'},ns)
        for name,value in ns['_SCREEN_LABELS'].items():
            self.assertIsInstance(name,str)
            self.assertEqual(len(value),3)
            self.assertTrue(all(isinstance(v,str) for v in value))
            self.assertEqual(ns['_resolve_callback_screen'](name),value)
        async def check_notifications():
            await ns['maybe_notify_admins'](object(),'fixture_event','Synthetic',[])
            self.assertEqual(recipients,[])
            configured.extend([101,202])
            await ns['maybe_notify_admins'](object(),'fixture_event','Synthetic',[])
            self.assertEqual(recipients,[101,202])
        asyncio.run(check_notifications())


if __name__ == '__main__':
    unittest.main()
