import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = "Crée une sauvegarde horodatée de la base SQLite ou PostgreSQL."

    def add_arguments(self, parser):
        parser.add_argument("--output-dir", default=str(settings.BASE_DIR / "backups"))

    def handle(self, *args, **options):
        output_dir = Path(options["output_dir"])
        output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
        if connection.vendor == "sqlite":
            source = Path(connection.settings_dict["NAME"])
            if not source.exists():
                raise CommandError(f"Base SQLite introuvable : {source}")
            destination = output_dir / f"database-{stamp}.sqlite3"
            shutil.copy2(source, destination)
        elif connection.vendor == "postgresql":
            destination = output_dir / f"database-{stamp}.dump"
            database_url = os.getenv("DATABASE_URL")
            if not database_url:
                raise CommandError("DATABASE_URL est requis pour pg_dump.")
            result = subprocess.run(["pg_dump", "--format=custom", "--file", str(destination), database_url], capture_output=True, text=True)
            if result.returncode:
                raise CommandError(result.stderr.strip() or "pg_dump a échoué.")
        else:
            raise CommandError(f"Moteur non supporté : {connection.vendor}")
        self.stdout.write(self.style.SUCCESS(f"Sauvegarde créée : {destination}"))
