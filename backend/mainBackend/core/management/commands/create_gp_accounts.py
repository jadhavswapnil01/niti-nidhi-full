"""Make a dashboard login for every village's Gram Panchayat that does not have one yet.

    python manage.py create_gp_accounts                     # all villages without a login
    python manage.py create_gp_accounts --reset gp_wagholi  # a new password for one login

New usernames and passwords are added to run/gp-credentials.csv (kept on this laptop only: it is in .gitignore).
Hand each panchayat its line; the dashboard asks for a new password at the first sign-in. Passwords are never
printed on screen. Running it again only adds villages that still have no login.
"""
import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.models import User
from core.panchayats import GP_ROLE, account_of, create_for, reset, villages

DEFAULT_CSV = Path(settings.BASE_DIR).parent.parent / 'run' / 'gp-credentials.csv'
FIELDS = ['village', 'taluka', 'username', 'password', 'made_on']


class Command(BaseCommand):
    help = 'Create a dashboard login for each Gram Panchayat (village) that has none'

    def add_arguments(self, parser):
        parser.add_argument('--csv', default=str(DEFAULT_CSV), help='file the new logins are added to')
        parser.add_argument('--reset', metavar='USERNAME', help='give this Gram Panchayat login a new password')

    def handle(self, *args, **opts):
        rows = []
        if opts['reset']:
            user = User.objects.filter(username=opts['reset'], role=GP_ROLE).select_related('panchayat').first()
            if not user:
                raise CommandError(f"No Gram Panchayat login called {opts['reset']}")
            rows.append(self.row(user, reset(user)))
        else:
            for loc in villages():
                if not account_of(loc):
                    user, password = create_for(loc)
                    rows.append(self.row(user, password))
        if rows:
            path = Path(opts['csv'])
            new_file = not path.exists()
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, 'a', newline='', encoding='utf-8') as f:
                out = csv.DictWriter(f, fieldnames=FIELDS)
                if new_file:
                    out.writeheader()
                out.writerows(rows)
            self.stdout.write(self.style.SUCCESS(f'{len(rows)} login(s) written to {path} (keep this file private)'))
        else:
            self.stdout.write('Every village already has a Gram Panchayat login.')

    @staticmethod
    def row(user, password):
        loc = user.panchayat
        return {'village': loc.name if loc else '', 'taluka': (loc.taluka or '') if loc else '', 'username': user.username,
                'password': password, 'made_on': timezone.localtime().strftime('%Y-%m-%d %H:%M')}
