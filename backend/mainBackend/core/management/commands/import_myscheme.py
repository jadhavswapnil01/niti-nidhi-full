"""Import schemes from the community myScheme PDF dump into the Scheme table.

    python manage.py import_myscheme                 # import everything in seed_data/raw
    python manage.py import_myscheme --limit 20 --dry-run
    python manage.py import_myscheme --path some/other/folder

* Idempotent: records are keyed by `source_key` (the PDF file name), so re-running updates
  imported schemes instead of duplicating them.
* Never touches schemes added by admins (`source='manual'`).
* Imported records are marked `verified=False` - the dump is a third-party scrape of
  myscheme.gov.in and can be outdated. Admins can review and flip `verified` from the dashboard/admin.
* Bulk imports are marked as already announced so citizens are not flooded with alerts;
  the scheduler announces only schemes that arrive later.
"""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from core.scheme_import import fields_from_pdf, upsert_scheme


class Command(BaseCommand):
    help = 'Import schemes from the community myScheme PDF dump (seed_data/raw)'

    def add_arguments(self, parser):
        parser.add_argument('--path', default=str(Path(settings.BASE_DIR) / 'seed_data' / 'raw'))
        parser.add_argument('--limit', type=int, default=0)
        parser.add_argument('--dry-run', action='store_true', help='parse only, write nothing')
        parser.add_argument('--announce', action='store_true',
                            help='let the scheduler alert citizens about schemes created by this import')

    def handle(self, *args, **opts):
        folder = Path(opts['path'])
        files = sorted(folder.glob('*.pdf'))
        if opts['limit']:
            files = files[:opts['limit']]
        if not files:
            self.stderr.write(f'No PDFs in {folder}. Run: python scripts/fetch_myscheme.py')
            return

        counts = {'created': 0, 'updated': 0, 'unchanged': 0, 'skipped': 0, 'failed': 0}
        for n, f in enumerate(files, 1):
            try:
                parsed = fields_from_pdf(f)
            except Exception as exc:
                counts['failed'] += 1
                self.stderr.write(f'  ! {f.name}: {exc}')
                continue
            if not parsed:
                counts['skipped'] += 1
                continue
            fields, docs = parsed
            if opts['dry_run']:
                if n <= 5:
                    self.stdout.write(f"{fields['name']} | {fields['department']} | {fields['ministry']} | criteria={fields['criteria']}")
                counts['created'] += 1
                continue
            result, obj = upsert_scheme(f.stem, fields, docs)
            counts[result] += 1
            if result == 'created' and not opts['announce']:
                obj.announced_at = timezone.now()
                obj.bulk_imported = True
                obj.save(update_fields=['announced_at', 'bulk_imported'])
            if n % 250 == 0:
                self.stdout.write(f'  {n}/{len(files)}...')

        self.stdout.write(self.style.SUCCESS(
            'Done: ' + ', '.join(f'{v} {k}' for k, v in counts.items()) + (' (dry run)' if opts['dry_run'] else '')))
