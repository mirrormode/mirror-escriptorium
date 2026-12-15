from django.db import migrations

# Right-to-left scripts that 0019_load_scripts left at the default
# 'horizontal-lr' (#950)
RTL_SCRIPTS = ['Aran', 'Elym', 'Narb', 'Prti', 'Sogo', 'Syre', 'Syrj', 'Syrn']


def set_rtl(apps, schema_editor):
    Script = apps.get_model('core', 'Script')
    # only the untouched default: keep a direction an admin chose
    Script.objects.filter(iso_code__in=RTL_SCRIPTS,
                          text_direction='horizontal-lr').update(text_direction='horizontal-rl')


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0087_instancesettings_default_user_permissions'),
    ]

    operations = [
        migrations.RunPython(set_rtl, migrations.RunPython.noop),
    ]
