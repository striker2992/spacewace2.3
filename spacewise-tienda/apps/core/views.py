import csv
import hashlib

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import forms as auth_forms
from django.contrib.auth import get_user_model
from django.contrib.auth import views as auth_views
from django.core.cache import cache
from django.db import connection
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render, resolve_url
from django.urls import reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.clientes.models import Cliente
from apps.contenedores.views import CatalogoView
from apps.core.mixins import es_personal, personal_requerido
from apps.cotizaciones.models import Cotizacion, Pedido
from apps.vendedores.models import Vendedor

from . import cuentas, reportes


def health_check(request):
    """Health check endpoint para monitoreo, Docker y Nginx."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return JsonResponse({"status": "ok", "db": "connected"})
    except Exception as e:
        return JsonResponse({"status": "error", "db": str(e)}, status=503)


def inicio(request):
    """Página de presentación y bienvenida de SpaceWise. El equipo interno va directo a su panel."""
    if es_personal(request.user):
        return redirect("dashboard")
    from apps.contenedores.models import Contenedor
    destacados = Contenedor.objects.filter(activo=True).order_by("-stock", "precio")[:6]
    total_contenedores = Contenedor.objects.filter(activo=True).count()
    return render(
        request,
        "core/inicio.html",
        {
            "destacados": destacados,
            "total_contenedores": total_contenedores,
        },
    )


@personal_requerido
def dashboard(request):
    """Panel del equipo interno: totales, resumen de cotizaciones y actividad reciente."""
    total_cot = Cotizacion.objects.count()

    def fila(estado, etiqueta, icono, tono):
        n = Cotizacion.objects.filter(estado=estado).count()
        pct = round(n * 100 / total_cot) if total_cot else 0
        return {"estado": estado, "etiqueta": etiqueta, "n": n, "pct": pct, "icono": icono, "tono": tono}

    resumen = [
        fila(Cotizacion.Estado.APROBADA, "Aprobadas", "file-text", "indigo"),
        fila(Cotizacion.Estado.RECHAZADA, "Rechazadas", "check", "green"),
        fila(Cotizacion.Estado.PENDIENTE, "Pendientes", "clock", "amber"),
        fila(Cotizacion.Estado.SOLICITADA, "Solicitadas por clientes", "users", "indigo"),
    ]

    return render(
        request,
        "core/dashboard.html",
        {
            "clientes_total": Cliente.objects.count(),
            "cotizaciones_abiertas": Cotizacion.objects.filter(
                estado__in=[Cotizacion.Estado.SOLICITADA, Cotizacion.Estado.PENDIENTE]
            ).count(),
            "solicitudes_total": Cotizacion.objects.filter(estado=Cotizacion.Estado.SOLICITADA).count(),
            # "Compras" = pedidos de la tienda que no se cancelaron.
            "compras_registradas": Pedido.objects.exclude(estado=Pedido.Estado.CANCELADO).count(),
            "vendedores_activos": Vendedor.objects.filter(user__is_active=True).count(),
            "pedidos_pendientes_total": Pedido.objects.filter(estado=Pedido.Estado.PENDIENTE).count(),
            "resumen": resumen,
            "recientes": Cotizacion.objects.select_related("cliente").prefetch_related("items", "servicios")[:4],
            "ultimos_pedidos": Pedido.objects.select_related("cliente")[:8],
        },
    )


@personal_requerido
def reporte_mensual(request):
    """RQ14: volumen de ventas y cotizaciones procesadas de un mes, con los últimos 12 meses."""
    anio, mes = reportes.leer_mes(request.GET.get("mes"))
    datos = reportes.reporte(anio, mes)
    if request.GET.get("formato") == "csv":
        return _reporte_csv(datos)
    actual = (anio, mes) == reportes.mes_actual()
    datos.update(
        mes_anterior="%d-%02d" % reportes.mover(anio, mes, -1),
        mes_siguiente=None if actual else "%d-%02d" % reportes.mover(anio, mes, 1),
        opciones_mes=reportes.opciones_mes(),
        es_mes_actual=actual,
    )
    return render(request, "core/reportes.html", datos)


def _reporte_csv(datos):
    a = datos["actual"]
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="reporte-spacewise-{a["clave"]}.csv"'
    resp.write("\ufeff")  # BOM: Excel reconoce los acentos
    w = csv.writer(resp, delimiter=";")  # Excel en español separa con punto y coma
    w.writerow([f"Reporte mensual SpaceWise - {a['nombre']}"])
    w.writerow([])
    w.writerow(["Mes", "Pedidos", "Ventas", "Ticket promedio", "Cotizaciones recibidas",
                "Aprobadas", "Rechazadas", "En curso", "Tasa de aprobación (%)", "Garantías"])
    for m in reversed(datos["serie"]):
        w.writerow([m["nombre"], m["pedidos"], round(m["ventas"]), round(m["ticket"]), m["recibidas"],
                    m["aprobadas"], m["rechazadas"], m["en_curso"],
                    "" if m["tasa_aprobacion"] is None else m["tasa_aprobacion"], m["garantias"]])
    w.writerow([])
    w.writerow([f"Contenedores más vendidos - {a['nombre']}"])
    w.writerow(["Contenedor", "Unidades", "Pedidos"])
    for v in datos["vendidos"]:
        w.writerow([v["contenedor__nombre"], v["cantidad"], v["pedidos"]])
    w.writerow([])
    w.writerow([f"Contenedores más cotizados - {a['nombre']}"])
    w.writerow(["Contenedor", "Cotizaciones", "Unidades"])
    for c in datos["cotizados"]:
        w.writerow([c["contenedor__nombre"], c["cotizaciones"], c["cantidad"]])
    w.writerow([])
    w.writerow([f"Clientes frecuentes - {a['nombre']}"])
    w.writerow(["Cliente", "Pedidos", "Total"])
    for c in datos["clientes"]:
        w.writerow([c["cliente__nombre"], c["pedidos"], round(c["total"] or 0)])
    return resp


def ip_cliente(request):
    """IP del visitante. Detrás del proxy de un hosting, REMOTE_ADDR es el proxy y la IP real viene
    en X-Forwarded-For; se toma la que agregó el último proxy confiable (no la que pueda inventar el cliente)."""
    if settings.IP_CABECERA:
        valor = request.META.get("HTTP_" + settings.IP_CABECERA.upper().replace("-", "_"), "").strip()
        if valor:
            return valor
    saltos = settings.PROXY_SALTOS
    reenviadas = [ip.strip() for ip in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if ip.strip()]
    if saltos and len(reenviadas) >= saltos:
        return reenviadas[-saltos]
    return request.META.get("REMOTE_ADDR", "")


class LoginView(auth_views.LoginView):
    """Login con destino según el rol: equipo interno -> dashboard; clientes -> catálogo.

    Si viene `?next=` (p. ej. el checkout) siempre se respeta.
    """

    redirect_authenticated_user = True

    def get_default_redirect_url(self):
        return resolve_url("dashboard" if es_personal(self.request.user) else "catalogo")

    # --- Intentos fallidos (SEG-12) ---
    # Por cuenta: tras LOGIN_MAX_INTENTOS fallos se bloquea LOGIN_BLOQUEO_MINUTOS (o hasta que la libere
    # un administrador). Por IP: un límite temporal frena a quien prueba muchas cuentas distintas.
    MSG_BLOQUEADA = (
        f"Tu cuenta está bloqueada por {settings.LOGIN_BLOQUEO_MINUTOS} minutos por demasiados intentos "
        "fallidos. Espera o contacta a un administrador de SpaceWise para desbloquearla antes."
    )

    def _clave_ip(self):
        return "login:ip:" + hashlib.sha256(ip_cliente(self.request).encode()).hexdigest()

    def _rechazar(self, mensaje, status):
        form = self.get_form()
        form.errors.clear()  # no se intenta autenticar
        form.add_error(None, mensaje)
        return self.render_to_response(self.get_context_data(form=form), status=status)

    def post(self, request, *args, **kwargs):
        if cache.get(self._clave_ip(), 0) >= settings.LOGIN_MAX_INTENTOS_IP:
            return self._rechazar(
                f"Demasiados intentos fallidos desde esta conexión. Espera {settings.LOGIN_BLOQUEO_MINUTOS} minutos.", 429
            )
        self.cuenta = cuentas.buscar_usuario(request.POST.get("username"))
        if self.cuenta is not None and cuentas.esta_bloqueada(self.cuenta):
            return self._rechazar(self.MSG_BLOQUEADA, 403)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        clave = self._clave_ip()
        cache.add(clave, 0, timeout=settings.LOGIN_BLOQUEO_MINUTOS * 60)
        cache.incr(clave)
        if self.cuenta is not None and cuentas.registrar_fallo(self.cuenta, ip_cliente(self.request)):
            form.errors.clear()
            form.add_error(None, self.MSG_BLOQUEADA)
        return super().form_invalid(form)

    def form_valid(self, form):
        cuentas.registrar_exito(form.get_user())
        return super().form_valid(form)


class _RecuperarClaveForm(auth_forms.PasswordResetForm):
    def get_users(self, email):
        # Mientras dure el bloqueo no se envía el enlace: cambiar la clave no lo acorta.
        return (u for u in super().get_users(email) if not cuentas.esta_bloqueada(u))


class OlvideClaveView(auth_views.PasswordResetView):
    """Envía el enlace para elegir una contraseña nueva. Por privacidad, la respuesta es la misma
    exista o no el correo. Máximo 5 solicitudes por hora desde la misma IP."""

    template_name = "registration/password_reset_form.html"
    form_class = _RecuperarClaveForm
    email_template_name = "registration/password_reset_email.txt"
    subject_template_name = "registration/password_reset_subject.txt"
    success_url = reverse_lazy("clave_enviada")

    def form_valid(self, form):
        clave = "reset:ip:" + hashlib.sha256(ip_cliente(self.request).encode()).hexdigest()
        cache.add(clave, 0, timeout=3600)
        if cache.incr(clave) > 5:
            return redirect(self.success_url)  # misma respuesta, pero sin enviar más correos
        return super().form_valid(form)


def admin_requerido(view):
    """Solo administradores (staff o superusuario); los vendedores no desbloquean cuentas."""

    @personal_requerido
    def envuelta(request, *args, **kwargs):
        if not (request.user.is_staff or request.user.is_superuser):
            messages.error(request, "Solo un administrador puede gestionar las cuentas bloqueadas.")
            return redirect("dashboard")
        return view(request, *args, **kwargs)

    return envuelta


@admin_requerido
def cuentas_bloqueadas(request):
    return render(request, "core/cuentas_bloqueadas.html", {"bloqueos": cuentas.cuentas_bloqueadas().order_by("-bloqueada_en")})


@admin_requerido
@require_POST
def desbloquear_cuenta(request, pk):
    usuario = get_object_or_404(get_user_model(), pk=pk)
    if cuentas.desbloquear(usuario, por=request.user):
        messages.success(request, f"Cuenta «{usuario.get_full_name() or usuario.username}» desbloqueada.")
    destino = request.POST.get("next", "")
    if destino and url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(destino)
    return redirect("cuentas_bloqueadas")
