import sqlite3
import tempfile
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from crm.models import AppSetting, User
from crm.management.commands.import_sqlite import import_database


class Command(BaseCommand):
    help = 'Create the original rich demo dataset in an empty CRM. Never overwrites user data.'
    def handle(self, *args, **options):
        if AppSetting.objects.filter(key='business_demo_activity_v1').exists():
            self.stdout.write('Demo already exists. No data changed.')
            return
        if User.objects.exists():
            raise CommandError('CRM contains users. Demo seeding requires an empty CRM.')
        from crm.legacy_seed import db, seed
        from crm.legacy_seed.migrations import migrate_staff, initialize_business
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'demo.sqlite3'
            with sqlite3.connect(path) as source:
                source.row_factory = sqlite3.Row
                source.executescript((db.BASE / 'schema.sql').read_text())
                migrate_staff(source)
                seed.populate(source)
                source.commit()
                initialize_business(source, True)
            counts = import_database(path)
        self.stdout.write(self.style.SUCCESS(f'Demo created: {counts["deals"]} deals, {counts["projects"]} projects.'))
