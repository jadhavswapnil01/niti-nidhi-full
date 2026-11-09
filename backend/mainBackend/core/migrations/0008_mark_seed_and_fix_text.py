from django.db import migrations

TEXT_FIELDS = ('name', 'description', 'eligibility', 'benefits', 'exclusions', 'application_process', 'ministry')


def forwards(apps, schema_editor):
    from core.scheme_import import fix_text

    Scheme = apps.get_model('core', 'Scheme')
    SchemeDocument = apps.get_model('core', 'SchemeDocument')

    # the initial community import is not "new" to citizens
    Scheme.objects.filter(source='myscheme_community').update(bulk_imported=True)

    # repair "â‚¹"-style mojibake that the first import version left in the text
    for sch in Scheme.objects.filter(source='myscheme_community').iterator():
        changed = []
        for f in TEXT_FIELDS:
            old = getattr(sch, f) or ''
            new = fix_text(old)
            if new != old:
                setattr(sch, f, new)
                changed.append(f)
        if changed:
            sch.save(update_fields=changed)
    for doc in SchemeDocument.objects.filter(scheme__source='myscheme_community').iterator():
        new = fix_text(doc.document_name)
        if new != doc.document_name:
            doc.document_name = new[:200]
            doc.save(update_fields=['document_name'])


class Migration(migrations.Migration):
    dependencies = [('core', '0007_scheme_bulk_imported')]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
