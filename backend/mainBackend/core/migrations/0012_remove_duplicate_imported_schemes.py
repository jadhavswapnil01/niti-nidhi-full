"""Remove imported schemes that are exact copies of another (same PDF stored twice in the community dataset).

Keeps the copy with the shortest source key ("ae" over "ae(1)"), moves citizens' saved bookmarks and any
review-queue links over to it, then deletes the copies. Schemes added by officials are never touched."""
from django.db import migrations


def dedupe(apps, schema_editor):
    Scheme = apps.get_model('core', 'Scheme')
    SavedScheme = apps.get_model('core', 'SavedScheme')
    SchemeBeneficiary = apps.get_model('core', 'SchemeBeneficiary')
    SchemeLead = apps.get_model('core', 'SchemeLead')
    groups = {}
    for s in Scheme.objects.exclude(source='manual').only('id', 'name', 'state', 'eligibility', 'benefits', 'source_key', 'verified'):
        groups.setdefault((s.name, s.state, s.eligibility, s.benefits), []).append(s)
    removed = 0
    for copies in groups.values():
        if len(copies) < 2:
            continue
        copies.sort(key=lambda s: (not s.verified, len(s.source_key or ''), s.source_key or ''))
        keep, extras = copies[0], copies[1:]
        for dup in extras:
            for saved in SavedScheme.objects.filter(scheme=dup):
                if SavedScheme.objects.filter(user_id=saved.user_id, scheme=keep).exists():
                    saved.delete()
                else:
                    saved.scheme = keep
                    saved.save(update_fields=['scheme'])
            SchemeBeneficiary.objects.filter(scheme=dup).update(scheme=keep)
            SchemeLead.objects.filter(scheme=dup).update(scheme=keep)
            dup.delete()
            removed += 1
    if removed:
        print(f'\n  removed {removed} duplicate imported schemes')


class Migration(migrations.Migration):
    dependencies = [('core', '0011_campaign_auto_start')]
    operations = [migrations.RunPython(dedupe, migrations.RunPython.noop)]
