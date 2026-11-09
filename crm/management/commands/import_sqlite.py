"""One-way, atomic import. Original SQLite is read-only and never modified."""

import hashlib
import sqlite3
from contextlib import closing
from datetime import datetime, timezone as dt_timezone
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.core.management.color import no_style
from django.db import connection, transaction
from django.utils.dateparse import parse_datetime
from crm.models import (
    User,
    Company,
    Deal,
    Proposal,
    ProposalItem,
    Project,
    ProjectTask,
    Payment,
    Event,
    AppSetting,
    Client,
    Ticket,
)

MODELS = [
    User,
    Client,
    Ticket,
    Company,
    Deal,
    Proposal,
    ProposalItem,
    Project,
    ProjectTask,
    Payment,
    Event,
    AppSetting,
]


def lock_import_target():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [42601831])


def import_database(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise CommandError("SQLite source does not exist.")
    fingerprint = hashlib.sha256(path.read_bytes()).hexdigest()
    marker = "sqlite_import_sha256"
    with (
        closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as source,
        transaction.atomic(),
    ):
        source.row_factory = sqlite3.Row
        if (
            source.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
            or source.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise CommandError("Source database failed integrity checks.")
        # Serialise imports; migrations must already be applied.
        lock_import_target()
        if AppSetting.objects.filter(pk=marker, value=fingerprint).exists():
            return None
        if any(model.objects.exists() for model in MODELS):
            raise CommandError("Target CRM is not empty. Import refused to protect existing data.")
        counts = {}
        for model in MODELS:
            table = model._meta.db_table
            if not source.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone():
                raise CommandError(f"Missing source table {table}.")
            rows = source.execute(f'SELECT * FROM "{table}"').fetchall()
            objects = []
            for row in rows:
                data = dict(row)
                if model is User:
                    salt, digest = data.pop("password_hash").split(":", 1)
                    email = data["email"].strip().lower()
                    data.update(
                        email=email,
                        username=email,
                        password=f"legacy_pbkdf2_sha256${salt}${digest}",
                        is_active=bool(data.pop("active")),
                        is_staff=data["role"] == "admin",
                    )
                for field in model._meta.concrete_fields:
                    key = field.attname
                    if key not in data:
                        continue
                    if field.get_internal_type() == "BooleanField":
                        data[key] = bool(data[key])
                    elif field.get_internal_type() == "DateTimeField":
                        value = parse_datetime(data[key])
                        if value is None:
                            raise CommandError(f"Invalid timestamp in {table}.{key}")
                        # Legacy SQL timestamps were UTC, ISO timestamps can carry their own offset.
                        data[key] = value if value.tzinfo else value.replace(tzinfo=dt_timezone.utc)
                    elif field.get_internal_type() == "DateField":
                        data[key] = datetime.strptime(data[key], "%Y-%m-%d").date()
                objects.append(model(**data))
            model.objects.bulk_create(objects)
            counts[table] = len(objects)
            if model.objects.count() != len(rows):
                raise CommandError(f"Count mismatch for {table}")
        # Explicit IDs must not cause collisions on the first new record.
        with connection.cursor() as cursor:
            for sql in connection.ops.sequence_reset_sql(no_style(), MODELS):
                cursor.execute(sql)
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        AppSetting.objects.create(key=marker, value=fingerprint)
        return counts


class Command(BaseCommand):
    help = (
        "Import the old SQLite CRM into an empty PostgreSQL database, preserving IDs and passwords."
    )

    def add_arguments(self, parser):
        parser.add_argument("source")

    def handle(self, *args, **options):
        counts = import_database(options["source"])
        if counts is None:
            self.stdout.write("This source was already imported. No data changed.")
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    "Imported: " + ", ".join(f"{name}={count}" for name, count in counts.items())
                )
            )
