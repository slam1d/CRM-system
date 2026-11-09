import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from crm.models import AppSetting, User
from crm.management.commands.import_sqlite import import_database, lock_import_target


class Command(BaseCommand):
    help = "Create the original rich demo dataset in an empty CRM. Never overwrites user data."

    @transaction.atomic
    def handle(self, *args, **options):
        lock_import_target()
        if AppSetting.objects.filter(key="business_demo_activity_v1").exists():
            call_command("seed_product_demo", stdout=self.stdout)
            self.stdout.write("Demo already exists. No data changed.")
            return
        if User.objects.exists():
            raise CommandError("CRM contains users. Demo seeding requires an empty CRM.")
        from crm.legacy_seed import db, seed
        from crm.legacy_seed.migrations import migrate_staff, initialize_business

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "demo.sqlite3"
            with closing(sqlite3.connect(path)) as source:
                source.row_factory = sqlite3.Row
                source.executescript((db.BASE / "schema.sql").read_text(encoding="utf-8"))
                migrate_staff(source)
                seed.populate(source)
                source.commit()
                initialize_business(source, True)
            counts = import_database(path)
        call_command("seed_product_demo", stdout=self.stdout)
        self.stdout.write(
            self.style.SUCCESS(
                f"Demo created: {counts['deals']} deals, {counts['projects']} projects."
            )
        )
