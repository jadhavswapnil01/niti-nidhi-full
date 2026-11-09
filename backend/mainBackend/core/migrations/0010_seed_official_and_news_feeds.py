from django.db import migrations

# Public RSS feeds that publishers provide for syndication. All of these allow fetching in robots.txt
# (checked again on every run). Officials can disable any of them or add more from the dashboard.
FEEDS = [
    ('PIB - Press Information Bureau (Govt. of India)', 'https://www.pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3', 'official'),
    ('Mahasamvad - DGIPR, Government of Maharashtra', 'https://mahasamvad.in/feed/', 'official'),
    ('The Hindu - National', 'https://www.thehindu.com/news/national/feeder/default.rss', 'news'),
    ('The Indian Express - India', 'https://indianexpress.com/section/india/feed/', 'news'),
]


def forwards(apps, schema_editor):
    SchemeFeed = apps.get_model('core', 'SchemeFeed')
    SchemeFeed.objects.filter(kind='hf_dataset').update(source_type='dataset')
    for name, url, source_type in FEEDS:
        if not SchemeFeed.objects.filter(url=url).exists():
            SchemeFeed.objects.create(name=name, kind='rss', url=url, source_type=source_type, enabled=True, trusted=False)


class Migration(migrations.Migration):
    dependencies = [('core', '0009_rss_feeds_and_leads')]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
