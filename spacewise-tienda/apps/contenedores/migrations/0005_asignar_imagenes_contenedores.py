from django.db import migrations

MAPA_IMAGENES = {
    ("20DC", "nuevo"): "contenedores/contenedor_20dc_nuevo.jpg",
    ("20DC", "usado"): "contenedores/contenedor_20dc_usado.jpg",
    ("40DC", "nuevo"): "contenedores/contenedor_40dc_nuevo.jpg",
    ("40DC", "usado"): "contenedores/contenedor_40dc_nuevo.jpg",
    ("40HC", "nuevo"): "contenedores/contenedor_40hc_nuevo.jpg",
    ("40HC", "usado"): "contenedores/contenedor_40hc_nuevo.jpg",
    ("40RF", "nuevo"): "contenedores/contenedor_40rf_usado.jpg",
    ("40RF", "usado"): "contenedores/contenedor_40rf_usado.jpg",
    ("20OT", "nuevo"): "contenedores/contenedor_20ot_nuevo.jpg",
    ("20OT", "usado"): "contenedores/contenedor_20ot_nuevo.jpg",
    ("20OF", "nuevo"): "contenedores/contenedor_20of_oficina.jpg",
    ("20OF", "usado"): "contenedores/contenedor_20of_oficina.jpg",
    ("40OF", "nuevo"): "contenedores/contenedor_20of_oficina.jpg",
    ("40OF", "usado"): "contenedores/contenedor_20of_oficina.jpg",
}


def asignar_imagenes(apps, schema_editor):
    Contenedor = apps.get_model("contenedores", "Contenedor")
    from django.db.models import Q
    for (tipo, condicion), ruta in MAPA_IMAGENES.items():
        Contenedor.objects.filter(
            Q(imagen="") | Q(imagen__isnull=True),
            tipo=tipo, condicion=condicion
        ).update(imagen=ruta)
    for (tipo, _), ruta in MAPA_IMAGENES.items():
        Contenedor.objects.filter(
            Q(imagen="") | Q(imagen__isnull=True),
            tipo=tipo
        ).update(imagen=ruta)


class Migration(migrations.Migration):
    dependencies = [
        ("contenedores", "0004_validaciones"),
    ]

    operations = [
        migrations.RunPython(asignar_imagenes, reverse_code=migrations.RunPython.noop),
    ]
