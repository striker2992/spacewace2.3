from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q
from django.utils import timezone

from apps.clientes.models import Cliente
from apps.contenedores.models import Contenedor, Servicio
from apps.cotizaciones.models import (
    Cotizacion,
    CotizacionItem,
    CotizacionServicio,
    Pedido,
    ItemPedido,
    ServicioPedido,
)
from apps.operaciones.models import Garantia, DetalleGarantia
from apps.vendedores.models import Vendedor

User = get_user_model()

# Precios de referencia en pesos chilenos, netos (sin IVA), basados en el mercado nacional.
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

# Catálogo base:
CATALOGO = [
    ("Contenedor 20' estándar", "20DC", "nuevo", 3900000, 15, "Coronel", "contenedores/contenedor_20dc_nuevo.jpg"),
    ("Contenedor 20' estándar", "20DC", "usado", 2100000, 22, "San Antonio", "contenedores/contenedor_20dc_usado.jpg"),
    ("Contenedor 40' estándar", "40DC", "nuevo", 5900000, 10, "Coronel", "contenedores/contenedor_40dc_nuevo.jpg"),
    ("Contenedor 40' High Cube", "40HC", "nuevo", 6500000, 8, "Valparaíso", "contenedores/contenedor_40hc_nuevo.jpg"),
    ("Contenedor 40' refrigerado", "40RF", "usado", 7500000, 3, "San Antonio", "contenedores/contenedor_40rf_usado.jpg"),
    ("Contenedor 20' Open Top", "20OT", "nuevo", 5200000, 4, "Coronel", "contenedores/contenedor_20ot_nuevo.jpg"),
    ("Contenedor oficina 20'", "20OF", "nuevo", 3300000, 2, "Coronel", "contenedores/contenedor_20of_oficina.jpg"),
]

# Catálogo complementario para poblar ubicaciones y variedad:
CATALOGO_EXTRA = [
    ("Contenedor 20' estándar Valparaíso", "20DC", "usado", 2250000, 12, "Valparaíso", "contenedores/contenedor_20dc_usado.jpg"),
    ("Contenedor 20' estándar Santiago", "20DC", "nuevo", 4100000, 9, "Santiago", "contenedores/contenedor_20dc_nuevo.jpg"),
    ("Contenedor 40' estándar San Antonio", "40DC", "usado", 3400000, 14, "San Antonio", "contenedores/contenedor_40dc_nuevo.jpg"),
    ("Contenedor 40' High Cube Santiago", "40HC", "nuevo", 6700000, 11, "Santiago", "contenedores/contenedor_40hc_nuevo.jpg"),
    ("Contenedor 40' High Cube San Antonio", "40HC", "usado", 3850000, 7, "San Antonio", "contenedores/contenedor_40hc_nuevo.jpg"),
    ("Contenedor 40' refrigerado Puerto Montt", "40RF", "usado", 7800000, 3, "Puerto Montt", "contenedores/contenedor_40rf_usado.jpg"),
    ("Contenedor 20' Open Top San Antonio", "20OT", "usado", 3600000, 3, "San Antonio", "contenedores/contenedor_20ot_nuevo.jpg"),
    ("Contenedor módulo faena 20'", "20OF", "nuevo", 3500000, 4, "Santiago", "contenedores/contenedor_20of_oficina.jpg"),
    ("Contenedor módulo caseta 20'", "20OF", "nuevo", 3800000, 3, "Antofagasta", "contenedores/contenedor_20of_oficina.jpg"),
]

CLIENTES_DATOS = [
    {
        "nombre": "Constructora Los Andes SpA",
        "rut": "76.432.189-4",
        "razon_social": "Constructora e Inversiones Los Andes SpA",
        "email": "contacto@constructora-andes.cl",
        "telefono": "+56 9 8456 1234",
        "direccion": "Av. Vitacura 5250, Las Condes, Santiago",
        "info": "Cliente corporativo con obras civiles en la RM y Valparaíso.",
    },
    {
        "nombre": "Agrícola San Fernando Ltda.",
        "rut": "77.892.401-2",
        "razon_social": "Sociedad Agrícola y Ganadera San Fernando Ltda.",
        "email": "adquisiciones@agricolasanfernando.cl",
        "telefono": "+56 9 9234 5678",
        "direccion": "Fundo El Trapiche s/n, San Fernando, O'Higgins",
        "info": "Bodegaje estanco para insumos agrícolas y fertilizantes.",
    },
    {
        "nombre": "Logística y Transporte Valparaíso S.A.",
        "rut": "96.781.230-8",
        "razon_social": "Logística Portuaria e Intermodal Valparaíso S.A.",
        "email": "operaciones@transvalpo.cl",
        "telefono": "+56 9 7654 3210",
        "direccion": "Muelle Prat 140, Valparaíso",
        "info": "Operador intermodal marítimo y terrestre.",
    },
    {
        "nombre": "Minera del Norte SpA",
        "rut": "78.910.320-K",
        "razon_social": "Compañía Minera del Norte Grande SpA",
        "email": "abastecimiento@mineranorte.cl",
        "telefono": "+56 9 6543 2109",
        "direccion": "Ruta 5 Norte km 1350, Antofagasta",
        "info": "Módulos habitacionales, casetas y bodegas en faena cordillerana.",
    },
    {
        "nombre": "Pesquera Austral Chile Ltda.",
        "rut": "79.234.567-3",
        "razon_social": "Pesquera y Procesadora Austral Chile Ltda.",
        "email": "bodegas@pesqueraaustral.cl",
        "telefono": "+56 9 5432 1098",
        "direccion": "Caleta Anahuac s/n, Puerto Montt",
        "info": "Uso continuo de contenedores refrigerados para exportación de salmón.",
    },
    {
        "nombre": "Ingeniería y Montajes del Sur",
        "rut": "76.543.210-9",
        "razon_social": "Montajes Industriales y Metalúrgica del Sur SpA",
        "email": "proyectos@montajesdelsur.cl",
        "telefono": "+56 9 4321 0987",
        "direccion": "Parque Industrial Escuadrón, Coronel",
        "info": "Talleres móviles en plantas de celulosa y astilleros.",
    },
    {
        "nombre": "Distribuidora Mayorista Central SpA",
        "rut": "77.123.456-7",
        "razon_social": "Distribuidora de Alimentos Central SpA",
        "email": "compras@distribuidoracentral.cl",
        "telefono": "+56 9 3210 9876",
        "direccion": "Camino a Melipilla 8900, Maipú, Santiago",
        "info": "Ampliación de capacidad logística en centro de distribución.",
    },
    {
        "nombre": "Forestal Biobío S.A.",
        "rut": "96.554.332-1",
        "razon_social": "Empresas Forestales y Madereras Biobío S.A.",
        "email": "faenas@forestalbiobio.cl",
        "telefono": "+56 9 2109 8765",
        "direccion": "Ruta 160 km 24, San Pedro de la Paz, Biobío",
        "info": "Casetas de control y bodegas en predios forestales.",
    },
    {
        "nombre": "Servicios Industriales San Antonio",
        "rut": "78.443.221-5",
        "razon_social": "Servicios Marítimos e Industriales San Antonio Ltda.",
        "email": "ventas@servicios-sanantonio.cl",
        "telefono": "+56 9 9876 5432",
        "direccion": "Acceso Puerto Lote 4, San Antonio",
        "info": "Acondicionamiento y mantención mecánica.",
    },
]

MEDIDAS = {
    "20DC": "Medidas internas: 5,90 x 2,35 x 2,39 m\nCapacidad: 33 m³\nCarga máxima: 28.000 kg",
    "40DC": "Medidas internas: 12,03 x 2,35 x 2,39 m\nCapacidad: 67 m³\nCarga máxima: 26.500 kg",
    "40HC": "Medidas internas: 12,03 x 2,35 x 2,69 m\nCapacidad: 76 m³\nCarga máxima: 26.500 kg",
    "40RF": "Medidas internas: 11,58 x 2,29 x 2,25 m\nTemperatura: -25 °C a +25 °C\nCarga máxima: 27.000 kg",
    "20OT": "Medidas internas: 5,90 x 2,35 x 2,34 m\nTecho removible con lona\nCarga máxima: 28.000 kg",
    "20OF": "Medidas internas: 5,90 x 2,35 x 2,39 m\nAislación térmica, ventana y puerta peatonal\nInstalación eléctrica básica",
}


class Command(BaseCommand):
    help = "Carga y actualiza datos de demostración realistas para poblar el catálogo, clientes, cotizaciones y pedidos."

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
        parser.add_argument(
            "--rellenar", action="store_true",
            help="Inyecta stock adicional, clientes, cotizaciones y pedidos aun si ya existen contenedores.",
        )

    def handle(self, *args, **options):
        clave_equipo = options.get("clave_equipo")
        if not clave_equipo:
            if not settings.DEBUG:
                raise CommandError("En producción usa: python manage.py seed --clave-equipo <una-clave-segura>")
            clave_equipo = None

        # 1. Superusuario admin
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "admin@example.com", clave_equipo or "admin1234")
            self.stdout.write("Usuario admin creado.")
        admin_user = User.objects.get(username="admin")

        # 2. Vendedores del equipo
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

        Vendedor.objects.get_or_create(user=admin_user, defaults={"codigo": "VEND-ADMIN"})

        # 3. Cliente compradora de la tienda online
        comprador, creado = User.objects.get_or_create(
            username="cliente",
            defaults={"first_name": "Camila", "last_name": "Fuentes", "email": "camila@ejemplo.cl"},
        )
        if creado:
            comprador.set_password("demo1234")
            comprador.save()

        cliente_camila, _ = Cliente.objects.get_or_create(
            usuario=comprador,
            defaults={
                "nombre": "Camila Fuentes",
                "rut": "12.345.678-5",
                "razon_social": "Fuentes y Cía.",
                "email": comprador.email,
                "telefono": "+56 9 5555 0101",
                "direccion": "Av. Costanera 1234, Coronel",
                "informacion_general": "Compradora web frecuente.",
            }
        )

        # 4. Servicios adicionales
        nuevos_servicios = 0
        for n, d, p, u in SERVICIOS:
            _, creado = Servicio.objects.get_or_create(
                nombre=n, defaults={"descripcion": d, "precio": p, "unidad": u}
            )
            nuevos_servicios += creado
        if nuevos_servicios:
            self.stdout.write(f"{nuevos_servicios} servicio(s) adicional(es) agregado(s).")

        if options.get("actualizar_precios"):
            n = sum(Servicio.objects.filter(nombre=nombre).update(precio=p) for nombre, _, p, _ in SERVICIOS)
            n += sum(
                Contenedor.objects.filter(nombre=nombre, condicion=c).update(precio=p)
                for nombre, _, c, p, _, _, _ in CATALOGO
            )
            self.stdout.write(f"Precios de referencia actualizados en {n} contenedor(es) y servicio(s).")

        # Asignar imágenes a los contenedores existentes que no tengan una asignada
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

        # Si ya hay contenedores y no se pidió --rellenar, detenemos aquí para compatibilidad con tests
        hay_contenedores = Contenedor.objects.exists()
        debe_rellenar = options.get("rellenar")

        if hay_contenedores and not debe_rellenar:
            self.stdout.write("Ya hay datos; usa --rellenar para inyectar pedidos, clientes y catálogo extendido.")
            return

        # 5. Cargar catálogo base
        for n, t, c, p, s, u, img in CATALOGO:
            Contenedor.objects.get_or_create(
                nombre=n, tipo=t, condicion=c, ubicacion=u,
                defaults={
                    "precio": p,
                    "stock": s,
                    "descripcion": f"{n} en condición {c}, listo para entrega en depósito de {u}.",
                    "especificaciones": MEDIDAS.get(t, ""),
                    "imagen": img,
                    "activo": True,
                }
            )

        # Cargar catálogo extendido
        for n, t, c, p, s, u, img in CATALOGO_EXTRA:
            Contenedor.objects.get_or_create(
                nombre=n, tipo=t, condicion=c, ubicacion=u,
                defaults={
                    "precio": p,
                    "stock": s,
                    "descripcion": f"{n} en condición {c}, listo para entrega en depósito de {u}.",
                    "especificaciones": MEDIDAS.get(t, ""),
                    "imagen": img,
                    "activo": True,
                }
            )

        # Estados especiales para variedad visual en catálogo
        cont_arrendado = Contenedor.objects.filter(tipo="40DC", condicion="nuevo").first()
        if cont_arrendado:
            cont_arrendado.estado = Contenedor.Estado.ARRENDADO
            cont_arrendado.save(update_fields=["estado"])

        cont_mantencion = Contenedor.objects.filter(tipo="40RF", condicion="usado").first()
        if cont_mantencion:
            cont_mantencion.estado = Contenedor.Estado.MANTENIMIENTO
            cont_mantencion.save(update_fields=["estado"])

        self.stdout.write(f"Catálogo listo: {Contenedor.objects.count()} contenedor(es) en total.")

        # 6. Clientes
        lista_clientes = [cliente_camila]
        for cd in CLIENTES_DATOS:
            c, _ = Cliente.objects.get_or_create(
                nombre=cd["nombre"],
                defaults={
                    "rut": cd["rut"],
                    "razon_social": cd["razon_social"],
                    "email": cd["email"],
                    "telefono": cd["telefono"],
                    "direccion": cd["direccion"],
                    "informacion_general": cd["info"],
                }
            )
            lista_clientes.append(c)

        self.stdout.write(f"Directorio de clientes listo: {Cliente.objects.count()} clientes registrados.")

        # 7. Cotizaciones
        hoy = timezone.localdate()
        contenedores_disponibles = list(Contenedor.objects.filter(estado=Contenedor.Estado.DISPONIBLE)[:6])
        servicios_disponibles = list(Servicio.objects.all()[:4])

        if Cotizacion.objects.count() < 7 and contenedores_disponibles:
            cot_planes = [
                (lista_clientes[1], vendedores[0], Cotizacion.Estado.APROBADA, Cotizacion.Origen.EQUIPO, 22, "Aprobada por gerencia de obras."),
                (lista_clientes[2], vendedores[1], Cotizacion.Estado.APROBADA, Cotizacion.Origen.EQUIPO, 16, "Aprobada para temporada de cosecha."),
                (lista_clientes[3], vendedores[2], Cotizacion.Estado.PENDIENTE, Cotizacion.Origen.EQUIPO, 6, "Enviada al jefe de compras portuario."),
                (lista_clientes[4], vendedores[0], Cotizacion.Estado.PENDIENTE, Cotizacion.Origen.EQUIPO, 4, "Pendiente de formalización por parte del mandante."),
                (lista_clientes[5], vendedores[1], Cotizacion.Estado.RECHAZADA, Cotizacion.Origen.EQUIPO, 12, "Rechazada por postergación de faena."),
                (cliente_camila, vendedores[2], Cotizacion.Estado.SOLICITADA, Cotizacion.Origen.WEB, 1, "Solicitud generada desde la tienda online."),
                (lista_clientes[6], vendedores[0], Cotizacion.Estado.SOLICITADA, Cotizacion.Origen.WEB, 0, "Requieren cotización formal para centro logístico."),
            ]

            for cli, vend, est, orig, dias_atras, notas in cot_planes:
                cot = Cotizacion.objects.create(
                    cliente=cli,
                    vendedor=vend,
                    estado=est,
                    origen=orig,
                    fecha=hoy - timedelta(days=dias_atras),
                    direccion_entrega=cli.direccion,
                    notas=notas,
                )
                c_item = contenedores_disponibles[cot.pk % len(contenedores_disponibles)]
                CotizacionItem.objects.create(
                    cotizacion=cot,
                    contenedor=c_item,
                    cantidad=1 + (cot.pk % 2),
                    precio_unitario=c_item.precio,
                )
                if servicios_disponibles:
                    s_item = servicios_disponibles[cot.pk % len(servicios_disponibles)]
                    CotizacionServicio.objects.create(
                        cotizacion=cot,
                        servicio=s_item,
                        cantidad=1,
                        precio_unitario=s_item.precio,
                    )
            self.stdout.write(f"Cotizaciones listas: {Cotizacion.objects.count()} en total.")

        # 8. Pedidos Web
        if Pedido.objects.count() < 6 and contenedores_disponibles:
            c1 = Contenedor.objects.filter(tipo="40DC", condicion="nuevo").first() or contenedores_disponibles[0]
            c2 = Contenedor.objects.filter(tipo="20DC", condicion="usado").first() or contenedores_disponibles[1]
            c3 = Contenedor.objects.filter(tipo="40RF").first() or contenedores_disponibles[2]
            c4 = Contenedor.objects.filter(tipo="20OF").first() or contenedores_disponibles[3]
            c5 = Contenedor.objects.filter(tipo="20DC", condicion="nuevo").first() or contenedores_disponibles[0]
            c6 = Contenedor.objects.filter(tipo="40HC").first() or contenedores_disponibles[1]

            s_transp = Servicio.objects.filter(nombre__icontains="Transporte").first() or servicios_disponibles[0]
            s_instal = Servicio.objects.filter(nombre__icontains="Instalación").first() or servicios_disponibles[1]
            s_candado = Servicio.objects.filter(nombre__icontains="Candado").first() or servicios_disponibles[2]

            pedidos_planes = [
                # (cliente, estado, fecha_dias, contenedor, cant, servicio, cant_s, notas)
                (lista_clientes[1], Pedido.Estado.COMPLETADO, 18, c1, 2, s_instal, 2, "Entrega y posicionamiento completados con éxito."),
                (lista_clientes[2], Pedido.Estado.COMPLETADO, 14, c2, 1, s_candado, 1, "Descarga en terreno conforme."),
                (lista_clientes[5], Pedido.Estado.DESPACHADO, 4, c3, 1, s_transp, 1, "En ruta con camión pluma hacia Puerto Montt."),
                (lista_clientes[4], Pedido.Estado.EN_PROCESO, 2, c4, 2, s_instal, 1, "Preparando módulos en depósito de Coronel."),
                (cliente_camila, Pedido.Estado.PENDIENTE, 0, c5, 1, None, 0, "Favor confirmar hora estimada de entrega."),
                (lista_clientes[7], Pedido.Estado.EN_PROCESO, 1, c6, 1, s_candado, 2, "Pago acreditado; preparando despacho."),
            ]

            for cli, est, dias, cont, cant_c, serv, cant_s, notas in pedidos_planes:
                ped = Pedido.objects.create(
                    cliente=cli,
                    estado=est,
                    direccion_entrega=cli.direccion,
                    telefono_contacto=cli.telefono,
                    notas=notas,
                )
                subtotal_items = cont.precio * cant_c
                ItemPedido.objects.create(
                    pedido=ped,
                    contenedor=cont,
                    cantidad=cant_c,
                    precio_unitario=cont.precio,
                )
                subtotal_serv = Decimal(0)
                if serv and cant_s:
                    subtotal_serv = serv.precio * cant_s
                    ServicioPedido.objects.create(
                        pedido=ped,
                        servicio=serv,
                        cantidad=cant_s,
                        precio_unitario=serv.precio,
                    )
                ped.total = subtotal_items + subtotal_serv
                ped.save(update_fields=["total"])

            self.stdout.write(f"Pedidos web listos: {Pedido.objects.count()} pedidos registrados.")

        # 9. Garantías
        pedidos_completados = list(Pedido.objects.filter(estado=Pedido.Estado.COMPLETADO))
        if Garantia.objects.count() < 3 and pedidos_completados:
            p_comp1 = pedidos_completados[0]
            p_comp2 = pedidos_completados[1] if len(pedidos_completados) > 1 else p_comp1

            item1 = p_comp1.items.first()
            item2 = p_comp2.items.first()

            # Garantía 1: Pendiente de revisión
            g1 = Garantia.objects.create(
                pedido=p_comp2,
                motivo="Ajuste requerido en manilla de cierre de puerta derecha; presenta resistencia al abrir.",
                estado=Garantia.Estado.PENDIENTE,
            )
            if item2:
                DetalleGarantia.objects.create(garantia=g1, contenedor=item2.contenedor)

            # Garantía 2: Aprobada y resuelta
            g2 = Garantia.objects.create(
                pedido=p_comp1,
                motivo="Filtración leve en junta de sellos de techo detectada durante las últimas lluvias.",
                estado=Garantia.Estado.APROBADA,
                resolucion="Se coordinó cuadrilla técnica a terreno. Se aplicó sellador marino de poliuretano y prueba hidráulica aprobada.",
                resuelta_por=admin_user,
                fecha_resolucion=timezone.now() - timedelta(days=5),
            )
            if item1:
                DetalleGarantia.objects.create(garantia=g2, contenedor=item1.contenedor)

            # Garantía 3: Rechazada con motivo fundado
            g3 = Garantia.objects.create(
                pedido=p_comp1,
                motivo="Abolladura en panel lateral posterior derecho.",
                estado=Garantia.Estado.RECHAZADA,
                resolucion="Rechazada tras peritaje fotográfico: el contenedor se entregó conforme en guía de despacho; el daño fue causado por impacto de montacargas del cliente en su faena.",
                resuelta_por=admin_user,
                fecha_resolucion=timezone.now() - timedelta(days=2),
            )
            if item1:
                DetalleGarantia.objects.create(garantia=g3, contenedor=item1.contenedor)

            self.stdout.write(f"Garantías listas: {Garantia.objects.count()} registradas.")

        self.stdout.write(self.style.SUCCESS("Datos inyectados exitosamente: base de datos completa y lista."))
