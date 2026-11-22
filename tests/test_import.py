import hashlib
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from datetime import timezone as dt_timezone
from django.core.management.base import CommandError
from django.test import TestCase
from crm.legacy_seed import db, seed
from crm.legacy_seed.migrations import migrate_staff, initialize_business
from crm.management.commands.import_sqlite import import_database, MODELS
from crm.models import User, Deal, Company, AppSetting


class ImportTests(TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "source.sqlite3"
        with closing(sqlite3.connect(self.path)) as source, source:
            source.row_factory = sqlite3.Row
            source.executescript((db.BASE / "schema.sql").read_text(encoding="utf-8"))
            migrate_staff(source)
            seed.populate(source)
            source.commit()
            initialize_business(source, True)
            source.execute(
                "UPDATE deals SET title='Пользовательские данные', created_at='2026-11-03 10:00:00' WHERE id=1"
            )
        self.original_hash = hashlib.sha256(self.path.read_bytes()).hexdigest()

    def test_import_preserves_every_source_field_and_sequences(self):
        counts = import_database(self.path)
        with closing(sqlite3.connect(self.path)) as source:
            source.row_factory = sqlite3.Row
            for model in MODELS:
                for old in source.execute(f'SELECT * FROM "{model._meta.db_table}"'):
                    old = dict(old)
                    obj = model.objects.get(pk=old.get("id", old.get("key")))
                    for key, value in old.items():
                        if key == "password_hash":
                            self.assertEqual(
                                obj.password, "legacy_pbkdf2_sha256$" + value.replace(":", "$")
                            )
                        elif key == "active":
                            self.assertEqual(obj.is_active, bool(value))
                        elif key == "created_at":
                            from django.utils.dateparse import parse_datetime

                            old_time = parse_datetime(value)
                            self.assertEqual(
                                obj.created_at,
                                old_time
                                if old_time.tzinfo
                                else old_time.replace(tzinfo=dt_timezone.utc),
                            )
                        elif key in ("due", "deadline"):
                            self.assertEqual(getattr(obj, key).isoformat(), value)
                        else:
                            self.assertEqual(getattr(obj, key), value, (model.__name__, key))
        self.assertEqual(counts["deals"], 40)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), self.original_hash)
        manager = User.objects.get(email="manager@example.test")
        self.assertTrue(manager.check_password("DemoManager2026!"))
        manager.refresh_from_db()
        self.assertTrue(manager.password.startswith("pbkdf2_sha256$"))
        fresh = Deal.objects.create(
            company=Company.objects.first(), owner=manager, title="After import"
        )
        self.assertGreater(fresh.id, 40)
        self.assertIsNone(import_database(self.path))
        self.assertTrue(Deal.objects.filter(pk=fresh.id).exists())

    def test_nonempty_destination_is_protected(self):
        User.objects.create_user(username="real", email="real@example.test", name="Real")
        with self.assertRaises(CommandError):
            import_database(self.path)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(Deal.objects.count(), 0)

    def test_failed_import_rolls_back_all_rows(self):
        with closing(sqlite3.connect(self.path)) as source, source:
            source.execute("DROP TABLE payments")
        with self.assertRaises(CommandError):
            import_database(self.path)
        self.assertFalse(User.objects.exists())
        self.assertFalse(Deal.objects.exists())
        self.assertFalse(AppSetting.objects.exists())
