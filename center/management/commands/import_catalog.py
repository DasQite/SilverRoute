from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from center.importer import load_catalog
import csv


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("file")

    def handle(self, file, **opts):
        try:
            n = load_catalog(Path(file).read_bytes())
        except (OSError, ValueError, csv.Error) as e:
            raise CommandError(str(e)) from e
        self.stdout.write(f"Загружено товаров: {n}")
