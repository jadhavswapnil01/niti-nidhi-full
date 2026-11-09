"""Seed Pune-district locations so citizens can pick where a complaint is.

    python manage.py seed_locations
    python manage.py seed_locations --demo-users     # also create a village admin + a citizen to try things with

Coordinates are approximate (town/village centres). Safe to re-run; add more rows to PLACES
(or create Locations in the Django admin) whenever you need them.
"""
from django.core.management.base import BaseCommand

from core.models import Location, User

# name, taluka, type, lat, lng
PLACES = [
    ('Pune', 'Haveli', 'city', 18.5204, 73.8567),
    ('Pimpri-Chinchwad', 'Haveli', 'city', 18.6298, 73.7997),
    ('Hinjewadi', 'Mulshi', 'village', 18.5912, 73.7389),
    ('Pirangut', 'Mulshi', 'village', 18.5230, 73.6860),
    ('Paud', 'Mulshi', 'village', 18.5250, 73.6200),
    ('Wagholi', 'Haveli', 'village', 18.5808, 73.9787),
    ('Loni Kalbhor', 'Haveli', 'village', 18.4800, 74.0040),
    ('Uruli Kanchan', 'Haveli', 'village', 18.4820, 74.1470),
    ('Khadakwasla', 'Haveli', 'village', 18.4430, 73.7710),
    ('Lonavala', 'Maval', 'town', 18.7481, 73.4072),
    ('Talegaon Dabhade', 'Maval', 'town', 18.7357, 73.6764),
    ('Dehu', 'Maval', 'village', 18.7180, 73.7640),
    ('Kamshet', 'Maval', 'village', 18.7600, 73.5800),
    ('Chakan', 'Khed', 'town', 18.7600, 73.8630),
    ('Alandi', 'Khed', 'town', 18.6770, 73.8970),
    ('Rajgurunagar', 'Khed', 'town', 18.8590, 73.8830),
    ('Junnar', 'Junnar', 'town', 19.2090, 73.8760),
    ('Narayangaon', 'Junnar', 'village', 19.1250, 73.9690),
    ('Manchar', 'Ambegaon', 'village', 19.0033, 73.9433),
    ('Shirur', 'Shirur', 'town', 18.8270, 74.3770),
    ('Daund', 'Daund', 'town', 18.4650, 74.5810),
    ('Saswad', 'Purandar', 'town', 18.3480, 74.0330),
    ('Bhor', 'Bhor', 'town', 18.1500, 73.8450),
    ('Velhe', 'Velhe', 'village', 18.2970, 73.6270),
    ('Baramati', 'Baramati', 'town', 18.1510, 74.5770),
    ('Indapur', 'Indapur', 'town', 18.1167, 75.0167),
]


class Command(BaseCommand):
    help = 'Seed Pune district locations (idempotent)'

    def add_arguments(self, parser):
        parser.add_argument('--demo-users', action='store_true')

    def handle(self, *args, **opts):
        created = 0
        for name, taluka, kind, lat, lng in PLACES:
            _, was_created = Location.objects.get_or_create(
                name=name, taluka=taluka,
                defaults=dict(
                    type=kind, latitude=lat, longitude=lng, district='Pune',
                    is_urban=kind in ('city', 'town'),
                    panchayat_name=f'{name} Gram Panchayat' if kind == 'village' else None,
                ),
            )
            created += was_created
        self.stdout.write(self.style.SUCCESS(f'{created} locations created, {len(PLACES) - created} already existed'))

        if opts['demo_users']:
            village = Location.objects.get(name='Hinjewadi')
            for username, pwd, role, phone, panchayat in [
                ('gp_demo', 'GpDemo@123', 'gram_panchayat_admin', '+919000011111', village),
                ('citizen_demo', 'Citizen@123', 'citizen', '+919000022222', None),
            ]:
                if not User.objects.filter(username=username).exists():
                    User.objects.create_user(username=username, password=pwd, role=role, phone_number=phone,
                                             email=f'{username}@example.com', panchayat=panchayat,
                                             is_staff=role != 'citizen')
                    self.stdout.write(f'  created {role}: {username} / {pwd}')
