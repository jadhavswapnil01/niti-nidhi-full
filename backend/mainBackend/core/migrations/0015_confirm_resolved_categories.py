"""Complaints already resolved by an official count as having a confirmed category (training data for triage)."""
from django.db import migrations


def confirm(apps, schema_editor):
    apps.get_model('core', 'Complaint').objects.filter(status='resolved').update(category_confirmed=True)


class Migration(migrations.Migration):
    dependencies = [('core', '0014_ai_triage')]
    operations = [migrations.RunPython(confirm, migrations.RunPython.noop)]
