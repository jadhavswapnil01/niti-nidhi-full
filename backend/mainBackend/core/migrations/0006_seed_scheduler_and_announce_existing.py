from django.db import migrations
from django.utils import timezone


def forwards(apps, schema_editor):
    Scheme = apps.get_model('core', 'Scheme')
    SchedulerSetting = apps.get_model('core', 'SchedulerSetting')
    SchemeFeed = apps.get_model('core', 'SchemeFeed')

    # Everything that exists before the scheduler is switched on counts as "already announced",
    # otherwise the first run would alert every citizen about ~2,000 old schemes.
    Scheme.objects.filter(announced_at__isnull=True).update(announced_at=timezone.now())

    SchedulerSetting.objects.get_or_create(pk=1)
    if not SchemeFeed.objects.filter(kind='hf_dataset').exists():
        SchemeFeed.objects.create(
            name='Community myScheme dataset',
            kind='hf_dataset',
            url='shrijayan/gov_myscheme',
            enabled=True,
            trusted=False,
        )


def backwards(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [('core', '0005_profiles_scheduler_feeds')]
    operations = [migrations.RunPython(forwards, backwards)]
