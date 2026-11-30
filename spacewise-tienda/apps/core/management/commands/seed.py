from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.clientes.models import Cliente
from apps.contenedores.models import Contenedor, Servicio
from apps.cotizaciones.models import Cotizacion, CotizacionItem, CotizacionServicio
from apps.vendedores.models import Vendedor

User = get_user_model()

# Precios de referencia en pesos chilenos, netos (sin IVA), basados en avisos y proveedores locales.
# Servicios adicionales del catálogo: (nombre, descripción, precio referencial, se cobra por).
# Se agregan aunque la base ya tenga datos (solo los que falten), así una base existente los recibe
# con volver a correr `seed`.
SERVICIOS = [
    ("Transporte y entrega", "Traslado en camión pluma hasta la dirección del cliente.", 1800, "km"),
    ("Instalación y nivelación", "Posicionamiento y nivelación del contenedor en terreno.", 180000, "servicio"),
    ("Modificación: ventana o puerta", "Corte e instalación de ventana o puerta peatonal.", 320000, "unidad"),
    ("Mantenimiento preventivo", "Revisión de estructura, sellos y pintura.", 120000, "visita"),
    ("Instalación eléctrica básica", "Tablero, enchufes e iluminación LED certificados.", 650000, "servicio"),
    ("Climatización", "Equipo de aire acondicionado split 12.000 BTU frío/calor instalado.", 520000, "unidad"),
    ("Aislación térmica", "Paneles aislantes en paredes y techo para oficinas o bodegas.", 1200000, "servicio"),
    ("Revestimiento interior", "Terminación interior en madera o paneles de PVC.", 950000, "servicio"),
    ("Piso vinílico", "Piso vinílico de alto tráfico sobre la base del contenedor.", 380000, "servicio"),
    ("Pintura personalizada", "Pintura exterior con los colores o el logo de la empresa.", 450000, "servicio"),
    ("Candado de seguridad (lockbox)", "Caja protectora y candado de alta seguridad para las puertas.", 75000, "unidad"),
    ("Grúa para descarga", "Grúa horquilla o pluma adicional para maniobras complejas.", 45000, "hora"),
    ("Limpieza y sanitización", "Lavado interior y sanitización, recomendado para refrigerados.", 90000, "servicio"),
]

# Contenedores de demostración: (nombre, tipo, condición, precio neto en CLP, stock, ubicación, imagen).
CATALOGO = [
    ("Contenedor 20' estándar", "20DC", "nuevo", 3900000, 15, "Coronel", "contenedores/contenedor_20dc_nuevo.jpg"),
    ("Contenedor 20' estándar", "20DC", "usado", 2100000, 22, "San Antonio", "contenedores/contenedor_20dc_usado.jpg"),
    ("Contenedor 40' estándar", "40DC", "nuevo", 5900000, 10, "Coronel", "contenedores/contenedor_40dc_nuevo.jpg"),
    ("Contenedor 40' High Cube", "40HC", "nuevo", 6500000, 8, "Valparaíso", "contenedores/contenedor_40hc_nuevo.jpg"),
    ("Contenedor 40' refrigerado", "40RF", "usado", 7500000, 3, "San Antonio", "contenedores/contenedor_40rf_usado.jpg"),
    ("Contenedor 20' Open Top", "20OT", "nuevo", 5200000, 4, "Coronel", "contenedores/contenedor_20ot_nuevo.jpg"),
    ("Contenedor oficina 20'", "20OF", "nuevo", 3300000, 2, "Coronel", "contenedores/contenedor_20of_oficina.jpg"),
]


class Command(BaseCommand):
    help = "Carga datos de demostración. En producción exige --clave-equipo para admin y vendedores."

    def add_arguments(self, parser):
        parser.add_argument(
            "--actualizar-precios", action="store_true",
            help="Pone los precios de referencia en los contenedores y servicios de demo que ya existen.",
        )
        parser.add_argument(
            "--clave-equipo",
            help="Contraseña para admin y vendedores (obligatoria con DJANGO_DEBUG=0: "
                 "las de ejemplo están publicadas en el README).",
        )

    def handle(self, *args, **options):
        clave_equipo = options.get("clave_equipo")
        if not clave_equipo:
            if not settings.DEBUG:
                raise CommandError("En producción usa: python manage.py seed --clave-equipo <una-clave-segura>")
            clave_equipo = None
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "admin@example.com", clave_equipo or "admin1234")
            self.stdout.write(f"Usuario admin / {'(tu clave)' if clave_equipo else 'admin1234'} creado.")

        vendedores = []
        for username, nombre in [("ana", "Ana Pérez"), ("luis", "Luis Soto"), ("marta", "Marta Rojas")]:
            user, creado = User.objects.get_or_create(
                username=username,
                defaults={"first_name": nombre.split()[0], "last_name": nombre.split()[1]},
            )
            if creado:
                user.set_password(clave_equipo or "demo1234")
                user.save()
            
            vendedor, _ = Vendedor.objects.get_or_create(
                user=user,
                defaults={"codigo": f"VEND-{username.upper()}"}
            )
            vendedores.append(vendedor)

        admin_user = User.objects.get(username="admin")
        Vendedor.objects.get_or_create(
            user=admin_user,
            defaults={"codigo": "VEND-ADMIN"}
        )

        # Cliente de la tienda
        comprador, creado = User.objects.get_or_create(
            username="cliente",
            defaults={"first_name": "Camila", "last_name": "Fuentes", "email": "camila@ejemplo.cl"},
        )
        if creado:
            comprador.set_password("demo1234")
            comprador.save()
            Cliente.objects.create(
                usuario=comprador, nombre="Camila Fuentes", rut="12.345.678-5",
                razon_social="Fuentes y Cía.", email=comprador.email,
                telefono="+56 9 5555 0101", direccion="Av. Costanera 1234, Coronel",
            )
            self.stdout.write("Cliente de tienda camila@ejemplo.cl / demo1234 creado.")

        nuevos = 0
        for n, d, p, u in SERVICIOS:
            _, creado = Servicio.objects.get_or_create(
                nombre=n, defaults={"descripcion": d, "precio": p, "unidad": u}
            )
            nuevos += creado
        if nuevos:
            self.stdout.write(f"{nuevos} servicio(s) adicional(es) agregado(s).")
        if options.get("actualizar_precios"):
            n = sum(Servicio.objects.filter(nombre=nombre).update(precio=p) for nombre, _, p, _ in SERVICIOS)
            n += sum(
                Contenedor.objects.filter(nombre=nombre, condicion=c).update(precio=p)
                for nombre, _, c, p, _, _, _ in CATALOGO
            )
            # Las cotizaciones y pedidos ya hechos conservan sus precios: son registros históricos.
            self.stdout.write(f"Precios de referencia actualizados en {n} contenedor(es) y servicio(s).")

        # Asignar imágenes a los contenedores existentes que no tengan una asignada
        from django.db.models import Q
        n_img = 0
        for nombre, t, c, _, _, _, img in CATALOGO:
            n_img += Contenedor.objects.filter(
                Q(imagen="") | Q(imagen__isnull=True),
                nombre=nombre, condicion=c
            ).update(imagen=img)
        for _, t, _, _, _, _, img in CATALOGO:
            n_img += Contenedor.objects.filter(
                Q(imagen="") | Q(imagen__isnull=True),
                tipo=t
            ).update(imagen=img)
        if n_img:
            self.stdout.write(f"Se asignaron imágenes a {n_img} contenedor(es) existente(s).")

        if Contenedor.objects.exists():
            self.stdout.write("Ya hay datos; no se cargó nada más.")
            return

        medidas = {
            "20DC": "Medidas internas: 5,90 x 2,35 x 2,39 m\nCapacidad: 33 m³\nCarga máxima: 28.000 kg",
            "40DC": "Medidas internas: 12,03 x 2,35 x 2,39 m\nCapacidad: 67 m³\nCarga máxima: 26.500 kg",
            "40HC": "Medidas internas: 12,03 x 2,35 x 2,69 m\nCapacidad: 76 m³\nCarga máxima: 26.500 kg",
            "40RF": "Medidas internas: 11,58 x 2,29 x 2,25 m\nTemperatura: -25 °C a +25 °C\nCarga máxima: 27.000 kg",
            "20OT": "Medidas internas: 5,90 x 2,35 x 2,34 m\nTecho removible con lona\nCarga máxima: 28.000 kg",
            "20OF": "Medidas internas: 5,90 x 2,35 x 2,39 m\nAislación térmica, ventana y puerta peatonal\nInstalación eléctrica básica",
        }
        contenedores = [
            Contenedor.objects.create(
                nombre=n, tipo=t, condicion=c, precio=p, stock=s, ubicacion=u,
                descripcion=f"{n} en condición {c}, listo para entrega en {u}.",
                especificaciones=medidas[t],
                imagen=img,
            )
            for n, t, c, p, s, u, img in CATALOGO
        ]
        # Algunos con otra disponibilidad, para ver los estados en el catálogo
        contenedores[2].estado = Contenedor.Estado.ARRENDADO
        contenedores[4].estado = Contenedor.Estado.MANTENIMIENTO
        for c in (contenedores[2], contenedores[4]):
            c.save(update_fields=["estado"])

        nombres = [
            "Agencia Alpha", "Construcciones S.A.", "Mercado Central", "Taller Mecánico",
            "Retail Sur", "Alimentos P&R", "Servicios Globales", "Alimentos Elementos",
        ]
        clientes = [
            Cliente.objects.create(
                nombre=n, email=f"contacto{i}@ejemplo.cl", telefono=f"+56 9 5555 00{i:02d}"
            )
            for i, n in enumerate(nombres, start=1)
        ]

        # Los 4 primeros se usan en las cotizaciones de ejemplo.
        servicios = [Servicio.objects.get(nombre=n) for n, *_ in SERVICIOS[:4]]

        hoy = timezone.localdate()
        estados_cot = ["aprobada", "pendiente", "rechazada", "pendiente", "aprobada", "pendiente"]
        for i, estado in enumerate(estados_cot):
            cot = Cotizacion.objects.create(
                cliente=clientes[i % len(clientes)],
                vendedor=vendedores[i % len(vendedores)],
                estado=estado,
                fecha=hoy - timedelta(days=i),
            )
            cont = contenedores[i % len(contenedores)]
            CotizacionItem.objects.create(
                cotizacion=cot, contenedor=cont, cantidad=1 + i % 3, precio_unitario=cont.precio
            )
            if i % 2 == 0:
                serv = servicios[i % len(servicios)]
                CotizacionServicio.objects.create(
                    cotizacion=cot, servicio=serv, cantidad=1, precio_unitario=serv.precio
                )

        # Una solicitud hecha por la clienta de la tienda, esperando valorización
        camila = Cliente.objects.filter(usuario__username="cliente").first()
        if camila:
            sol = Cotizacion.objects.create(
                cliente=camila, estado=Cotizacion.Estado.SOLICITADA, origen=Cotizacion.Origen.WEB,
                fecha_requerida=hoy + timedelta(days=20), direccion_entrega=camila.direccion,
                notas="Lo necesito como bodega para una obra.",
            )
            CotizacionItem.objects.create(
                cotizacion=sol, contenedor=contenedores[0], cantidad=2, precio_unitario=contenedores[0].precio
            )
            CotizacionServicio.objects.create(
                cotizacion=sol, servicio=servicios[0], cantidad=25, precio_unitario=servicios[0].precio
            )

        self.stdout.write(self.style.SUCCESS("Datos de demostración cargados."))