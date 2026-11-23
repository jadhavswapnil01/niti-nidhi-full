"""Gram Panchayat logins: one dashboard account per village.

Complaints from a village go to its Gram Panchayat first; the Zilla Parishad takes them over when the panchayat
escalates one or its deadline passes. That only works when every village has a login, so they are made here:
`manage.py create_gp_accounts` for all villages at once, and the Zilla Parishad's "Panchayat accounts" page for one
village or a password reset. Passwords made here are random and must be changed at the first sign-in.
"""
import re
import secrets
import string

from django.db.models import Count, Q

from .models import Location, User

GP_ROLE = 'gram_panchayat_admin'


def villages():
    """Places with a Gram Panchayat (towns and cities are handled by the Zilla Parishad directly)."""
    return Location.objects.filter(type='village', is_urban=False).order_by('taluka', 'name')


def new_password(length=14):
    """Random, and always passes the password rules (upper and lower case, a digit and a symbol)."""
    letters = string.ascii_letters + string.digits + '@#%+=-'
    while True:
        pw = ''.join(secrets.choice(letters) for _ in range(length))
        if (any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw)
                and any(c in '@#%+=-' for c in pw)):
            return pw


def username_for(location):
    base = 'gp_' + (re.sub(r'[^a-z0-9]+', '_', location.name.lower()).strip('_') or 'village')
    name, n = base, 2
    while User.objects.filter(username=name).exists():
        name, n = f'{base}_{n}', n + 1
    return name


def account_of(location):
    return User.objects.filter(role=GP_ROLE, panchayat=location, is_active=True).order_by('date_joined').first()


def create_for(location):
    """(user, password) for a new login of this village's Gram Panchayat."""
    password = new_password()
    user = User.objects.create_user(
        username=username_for(location), password=password, role=GP_ROLE, panchayat=location, phone_number='',
        first_name=(location.panchayat_name or f'{location.name} Gram Panchayat')[:150], must_change_password=True)
    return user, password


def reset(user):
    password = new_password()
    user.set_password(password)
    user.must_change_password = True
    user.save(update_fields=['password', 'must_change_password', 'updated_at'])
    return password


def overview():
    """One row per village: its login (if any), last sign-in and complaints still open in its queue."""
    open_counts = dict(villages().annotate(n=Count('complaints', filter=Q(complaints__status__in=['pending', 'in_progress'])))
                       .values_list('id', 'n'))
    rows = []
    for loc in villages():
        gp = account_of(loc)
        rows.append({
            'location': str(loc.id), 'village': loc.name, 'taluka': loc.taluka, 'panchayat_name': loc.panchayat_name,
            'user_id': str(gp.id) if gp else None, 'username': gp.username if gp else None,
            'name': gp.get_full_name() if gp else '', 'phone_number': gp.phone_number if gp else '',
            'last_login': gp.last_login if gp else None, 'must_change_password': gp.must_change_password if gp else False,
            'open_complaints': open_counts.get(loc.id, 0),
        })
    return rows
