from cryptography.fernet import Fernet
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Print a new encryption key. Store it in MIHL_ENCRYPTION_KEYS and back it up safely."

    def handle(self, *args, **options):
        self.stdout.write(Fernet.generate_key().decode())
