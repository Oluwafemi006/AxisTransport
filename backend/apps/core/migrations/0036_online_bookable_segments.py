from django.db import migrations

# État de départ décidé par l'agence ; ensuite le réglage se change par trajet dans /admin.
OPEN = {("Parakou", "Bohicon"): (True, False), ("Parakou", "Cotonou"): (True, True)}


def close_others(apps, schema_editor):
    SegmentFare = apps.get_model("core", "SegmentFare")
    for fare in SegmentFare.objects.select_related("start__location", "end__location"):
        names = (fare.start.location.name, fare.end.location.name)
        fare.online_forward, fare.online_backward = OPEN.get(names, (False, False))
        fare.save(update_fields=["online_forward", "online_backward"])


class Migration(migrations.Migration):
    dependencies = [("core", "0035_sales_rules")]
    operations = [migrations.RunPython(close_others, migrations.RunPython.noop)]
