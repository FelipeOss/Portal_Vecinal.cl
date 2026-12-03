import logging
from functools import wraps

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .forms import (
    EspacioComunForm,
    JuntaVecinalForm,
    PresidenteForm,
    SolicitudDocumentoForm,
    SolicitudEspacioForm,
)
from .models import (
    Comuna,
    Documento,
    EspacioComun,
    Hogar,
    JuntaVecinal,
    Solicitud,
    TipoDocumento,
    Usuario,
)
from .services import (
    TIPO_COMPROBANTE,
    TIPO_MANUAL,
    crear_solicitud_documento,
    crear_solicitud_espacio,
    crear_solicitud_revision,
    enviar_certificado_por_email,
    es_solicitud_manual,
    nombre_certificado,
    nombre_comprobante,
    resolver_solicitud,
)
from .utils import normalizar_rut

logger = logging.getLogger(__name__)

ESTADOS_PLANTILLA = {
    "pendiente": "en_revision",
    "aprobada": "aprobada",
    "listo": "listo",
    "rechazada": "rechazada",
    "anulada": "rechazada",
}

ESPACIO_COMUN = "uso de espacio común"


def _respuesta_pdf(solicitud):
    documento = solicitud.documentos.order_by("-fecha_emision").first()
    if documento is None or not documento.archivo:
        raise Http404("La solicitud no tiene un documento disponible.")
    nombre = (
        nombre_comprobante(solicitud)
        if solicitud.espacio_comun_id
        else nombre_certificado(solicitud)
    )
    return FileResponse(
        documento.archivo.open("rb"),
        as_attachment=True,
        filename=nombre,
        content_type="application/pdf",
    )


def destino_por_rol(usuario):
    if usuario.rol == "vecino":
        return "vecino_inicio"
    if usuario.rol == "presidente":
        return "presidente_inicio"
    return "admin_inicio"


def junta_activa_de(usuario):
    if not usuario.hogar_id:
        return True
    return usuario.hogar.junta_vecinal.activa


def solo_roles(*roles):
    def decorador(vista):
        @wraps(vista)
        @login_required(login_url="login")
        def envoltorio(request, *args, **kwargs):
            if request.user.rol not in roles:
                messages.error(request, "No tienes permiso para acceder a esa sección.")
                return redirect(destino_por_rol(request.user))
            if request.user.rol in ("vecino", "presidente") and not junta_activa_de(
                request.user
            ):
                logout(request)
                messages.error(
                    request,
                    "La junta de vecinos está inactiva. Contacta al administrador.",
                )
                return redirect("login")
            return vista(request, *args, **kwargs)

        return envoltorio

    return decorador


def presentar_solicitud(solicitud):
    es_espacio = solicitud.espacio_comun_id is not None
    fecha_uso = (
        solicitud.fecha_uso.strftime("%d-%m-%Y") if solicitud.fecha_uso else ""
    )
    hora_uso = solicitud.hora_uso.strftime("%H:%M") if solicitud.hora_uso else ""
    responsable = solicitud.responsable or (
        solicitud.solicitante.get_full_name() or solicitud.solicitante.username
    )
    return {
        "id": solicitud.pk,
        "codigo": solicitud.folio,
        "tipo": solicitud.tipo_solicitud.nombre,
        "categoria": "espacio_comun" if es_espacio else "documento",
        "fecha": timezone.localtime(solicitud.fecha_solicitud).strftime("%d-%m-%Y %H:%M"),
        "estado": ESTADOS_PLANTILLA.get(solicitud.estado, "rechazada"),
        "vecino": solicitud.solicitante.get_full_name() or solicitud.solicitante.username,
        "rut": solicitud.solicitante.rut,
        "motivo": solicitud.observacion,
        "comentario": solicitud.comentario_revision,
        "espacio": solicitud.espacio_comun.titulo if es_espacio else "",
        "fecha_uso": fecha_uso,
        "hora_uso": hora_uso,
        "responsable": responsable if es_espacio else "",
        "uso": (
            {
                "fecha": fecha_uso,
                "horario": hora_uso,
                "responsable": responsable,
            }
            if es_espacio
            else None
        ),
    }


def inicio(request):
    if request.user.is_authenticated:
        return redirect(destino_por_rol(request.user))
    return redirect("login")


def login_view(request):
    if request.user.is_authenticated:
        return redirect(destino_por_rol(request.user))

    if request.method == "POST":
        email = request.POST.get("correo", "").strip()
        clave = request.POST.get("clave", "").strip()
        usuario = (
            Usuario.objects.select_related("tipo_usuario", "hogar__junta_vecinal")
            .filter(email__iexact=email)
            .first()
        )

        if usuario is None or not usuario.is_active:
            messages.error(request, "No existe una cuenta activa con ese correo.")
        elif (
            usuario.rol in ("vecino", "presidente")
            and usuario.hogar_id
            and not usuario.hogar.junta_vecinal.activa
        ):
            messages.error(
                request,
                "La junta de vecinos está inactiva. Contacta al administrador.",
            )
        else:
            es_vecino = (
                usuario.tipo_usuario is not None
                and usuario.tipo_usuario.nombre.lower() == "vecino"
            )
            if es_vecino:
                valido = bool(clave) and normalizar_rut(clave) == usuario.rut
            else:
                valido = usuario.check_password(clave)

            if valido:
                login(
                    request,
                    usuario,
                    backend="django.contrib.auth.backends.ModelBackend",
                )
                return redirect(destino_por_rol(usuario))

            messages.error(
                request,
                "Credenciales incorrectas. Revisa tu correo y tu contraseña o RUT.",
            )

    return render(request, "web/login.html")


def salir(request):
    logout(request)
    return redirect("login")


@solo_roles("vecino")
def vecino_inicio(request):
    solicitudes = Solicitud.objects.filter(solicitante=request.user).select_related(
        "tipo_solicitud", "espacio_comun", "solicitante"
    )
    recientes = [presentar_solicitud(s) for s in solicitudes.order_by("-fecha_solicitud")[:5]]
    contexto = {
        "total": solicitudes.count(),
        "en_revision": solicitudes.filter(estado="pendiente").count(),
        "documentos": Documento.objects.filter(solicitud__solicitante=request.user).count(),
        "recientes": recientes,
        "notificaciones": request.user.notificaciones.all()[:5],
    }
    return render(request, "web/vecino/inicio.html", contexto)


@solo_roles("vecino")
def vecino_solicitar(request):
    if request.method == "POST":
        form = SolicitudDocumentoForm(request.POST)
        if form.is_valid():
            tipo = form.cleaned_data["tipo"]
            motivo = form.cleaned_data["motivo"]

            if es_solicitud_manual(tipo):
                try:
                    solicitud = crear_solicitud_revision(request.user, tipo, motivo)
                except ValidationError as error:
                    form.add_error(None, error)
                else:
                    messages.success(
                        request,
                        f"Solicitud {solicitud.folio} enviada. Está en revisión "
                        "por la directiva de tu junta.",
                    )
                    return redirect("vecino_solicitudes")
            else:
                try:
                    solicitud, _ = crear_solicitud_documento(
                        request.user, tipo, motivo
                    )
                except ValidationError as error:
                    form.add_error(None, error)
                else:
                    try:
                        enviar_certificado_por_email(solicitud)
                    except Exception:
                        logger.exception(
                            "No se pudo enviar el certificado %s", solicitud.folio
                        )
                        messages.warning(
                            request,
                            "El certificado se generó correctamente, pero no se pudo "
                            "enviar por correo. Puedes descargarlo desde Mis solicitudes.",
                        )
                    else:
                        messages.success(
                            request,
                            f"Solicitud {solicitud.folio} generada y enviada a "
                            f"{request.user.email}.",
                        )
                    return redirect(
                        f"{reverse('vecino_solicitudes')}?descargar={solicitud.pk}"
                    )
        else:
            messages.error(request, "Revisa los datos del formulario.")
    else:
        form = SolicitudDocumentoForm()

    habilitados = set(form.fields["tipo"].queryset.values_list("pk", flat=True))
    tipos = [
        {
            "codigo": tipo.pk,
            "nombre": tipo.nombre,
            "descripcion": "",
            "disponible": tipo.pk in habilitados,
        }
        for tipo in TipoDocumento.objects.filter(activo=True).exclude(
            nombre__iexact=TIPO_COMPROBANTE
        )
    ]
    contexto = {
        "tipos": tipos,
        "form": form,
        "cat_inicial": request.GET.get("cat", "documento"),
    }
    return render(request, "web/vecino/solicitar.html", contexto)


@solo_roles("vecino")
def vecino_espacios(request):
    junta = _junta_de(request.user)
    espacios = (
        EspacioComun.objects.filter(
            junta_vecinal=junta, visible=True, junta_vecinal__activa=True
        ).order_by("titulo")
        if junta
        else EspacioComun.objects.none()
    )
    solicitudes = (
        Solicitud.objects.filter(
            solicitante=request.user, espacio_comun__isnull=False
        )
        .select_related("tipo_solicitud", "espacio_comun", "solicitante")
        .order_by("-fecha_solicitud")
    )

    if request.method == "POST":
        if junta is None:
            messages.error(request, "Tu usuario no tiene una junta asignada.")
            return redirect("vecino_inicio")
        espacio_id = request.POST.get("espacio")
        espacio = get_object_or_404(
            EspacioComun, pk=espacio_id, junta_vecinal=junta, visible=True
        )
        form = SolicitudEspacioForm(request.POST, usuario=request.user)
        if form.is_valid():
            try:
                solicitud = crear_solicitud_espacio(
                    request.user,
                    espacio,
                    form.cleaned_data["fecha_uso"],
                    form.cleaned_data["hora_uso"],
                    form.cleaned_data["responsable"],
                    form.cleaned_data["justificacion"],
                )
            except ValidationError as error:
                messages.error(request, error.messages[0])
            else:
                messages.success(
                    request,
                    f"Solicitud {solicitud.folio} enviada. Está pendiente de "
                    "revisión por la directiva.",
                )
                return redirect("vecino_solicitudes")
        else:
            messages.error(request, "Revisa los datos de la solicitud.")
    else:
        form = SolicitudEspacioForm(usuario=request.user)

    contexto = {
        "espacios": espacios,
        "solicitudes": [presentar_solicitud(s) for s in solicitudes],
        "form": form,
    }
    return render(request, "web/vecino/espacios.html", contexto)


@solo_roles("vecino")
def vecino_solicitudes(request):
    categoria = request.GET.get("cat")
    solicitudes = Solicitud.objects.filter(solicitante=request.user).select_related(
        "tipo_solicitud", "espacio_comun", "solicitante"
    )
    items = [presentar_solicitud(s) for s in solicitudes.order_by("-fecha_solicitud")]
    n_documentos = sum(1 for i in items if i["categoria"] == "documento")
    n_espacios = len(items) - n_documentos

    if categoria == "documento":
        items = [i for i in items if i["categoria"] == "documento"]
    elif categoria == "espacio_comun":
        items = [i for i in items if i["categoria"] == "espacio_comun"]

    contexto = {
        "solicitudes": items,
        "cat": categoria,
        "n_todas": len(items) if categoria is None else len(solicitudes),
        "n_documentos": n_documentos,
        "n_espacios": n_espacios,
        "descarga_url": "",
    }

    descargar = request.GET.get("descargar")
    if descargar and descargar.isdigit():
        propia = Solicitud.objects.filter(
            pk=descargar, solicitante=request.user
        ).first()
        if propia:
            contexto["descarga_url"] = reverse(
                "vecino_solicitud_pdf", args=[propia.pk]
            )

    return render(request, "web/vecino/solicitudes.html", contexto)


@solo_roles("vecino")
def vecino_solicitud_detalle(request, pk):
    solicitud = get_object_or_404(Solicitud, pk=pk, solicitante=request.user)

    if request.GET.get("descargar"):
        return _respuesta_pdf(solicitud)

    presentada = presentar_solicitud(solicitud)
    if presentada["categoria"] == "espacio_comun":
        if presentada["estado"] == "aprobada":
            pasos = [
                {"texto": "Solicitud registrada", "detalle": presentada["fecha"], "estado": "hecho"},
                {"texto": "Revisión de la directiva", "detalle": "", "estado": "hecho"},
                {"texto": "Comprobante emitido", "detalle": "", "estado": "hecho"},
            ]
        elif presentada["estado"] == "rechazada":
            pasos = [
                {"texto": "Solicitud registrada", "detalle": presentada["fecha"], "estado": "hecho"},
                {"texto": "Revisión de la directiva", "detalle": "", "estado": "hecho"},
                {"texto": "Solicitud rechazada", "detalle": "", "estado": "hecho"},
            ]
        else:
            pasos = [
                {"texto": "Solicitud registrada", "detalle": presentada["fecha"], "estado": "hecho"},
                {"texto": "Revisión de la directiva", "detalle": "", "estado": "activo"},
                {"texto": "Respuesta de la directiva", "detalle": "", "estado": ""},
            ]
    else:
        pasos = [
            {
                "texto": "Solicitud registrada",
                "detalle": presentada["fecha"],
                "estado": "hecho",
            },
            {"texto": "Seguimiento", "detalle": "", "estado": "hecho"},
            {"texto": "Documento listo", "detalle": "", "estado": "hecho"},
        ]
    return render(
        request, "web/vecino/solicitud_detalle.html", {"s": presentada, "pasos": pasos}
    )


@solo_roles("vecino")
def vecino_solicitud_pdf(request, pk):
    solicitud = get_object_or_404(Solicitud, pk=pk, solicitante=request.user)
    return _respuesta_pdf(solicitud)


@solo_roles("vecino")
def vecino_notificaciones(request):
    notificaciones = list(
        request.user.notificaciones.select_related("solicitud")[:50]
    )
    request.user.notificaciones.filter(leida=False).update(leida=True)
    return render(
        request, "web/vecino/notificaciones.html", {"notificaciones": notificaciones}
    )


def _junta_de(usuario):
    return usuario.hogar.junta_vecinal if usuario.hogar_id else None


def _solicitudes_presidente(usuario):
    junta = _junta_de(usuario)
    if junta is None:
        return Solicitud.objects.none()
    return (
        Solicitud.objects.filter(solicitante__hogar__junta_vecinal=junta)
        .filter(
            Q(tipo_solicitud__nombre__iexact=TIPO_MANUAL)
            | Q(espacio_comun__isnull=False, espacio_comun__junta_vecinal=junta)
        )
        .select_related(
            "solicitante__hogar__junta_vecinal",
            "tipo_solicitud",
            "revisado_por",
            "espacio_comun",
        )
    )


@solo_roles("presidente")
def presidente_inicio(request):
    solicitudes = _solicitudes_presidente(request.user)
    junta = _junta_de(request.user)
    contexto = {
        "n_por_revisar": solicitudes.filter(estado="pendiente").count(),
        "n_aprobadas": solicitudes.filter(estado__in=["listo", "aprobada"]).count(),
        "n_rechazadas": solicitudes.filter(estado="rechazada").count(),
        "n_espacios": EspacioComun.objects.filter(junta_vecinal=junta).count()
        if junta
        else 0,
        "n_vecinos": Usuario.objects.filter(hogar__junta_vecinal=junta).count()
        if junta
        else 0,
        "por_revisar": [
            presentar_solicitud(s) for s in solicitudes.filter(estado="pendiente")[:5]
        ],
        "n_documentos": Documento.objects.filter(
            solicitud__solicitante__hogar__junta_vecinal=junta
        ).count()
        if junta
        else 0,
    }
    return render(request, "web/presidente/inicio.html", contexto)


@solo_roles("presidente")
def presidente_junta(request):
    junta = _junta_de(request.user)
    if junta is None:
        messages.error(request, "Tu usuario no tiene una junta asignada.")
        return redirect("presidente_inicio")

    vecinos = (
        Usuario.objects.filter(hogar__junta_vecinal=junta)
        .select_related("tipo_usuario", "hogar")
        .order_by("first_name", "last_name")
    )
    presidentes = vecinos.filter(tipo_usuario__nombre__iexact="Presidente")
    espacios = junta.espacios_comunes.select_related("creado_por").all()
    solicitudes = (
        Solicitud.objects.filter(solicitante__hogar__junta_vecinal=junta)
        .select_related("tipo_solicitud", "solicitante", "espacio_comun")
        .order_by("-fecha_solicitud")[:10]
    )
    contexto = {
        "junta": junta,
        "vecinos": vecinos,
        "presidentes": presidentes,
        "espacios": espacios,
        "solicitudes": [presentar_solicitud(s) for s in solicitudes],
        "form": EspacioComunForm(),
    }
    return render(request, "web/presidente/junta.html", contexto)


@solo_roles("presidente")
def presidente_espacio_crear(request):
    if request.method != "POST":
        return redirect("presidente_junta")
    junta = _junta_de(request.user)
    if junta is None:
        messages.error(request, "Tu usuario no tiene una junta asignada.")
        return redirect("presidente_inicio")

    form = EspacioComunForm(request.POST)
    if form.is_valid():
        espacio = form.save(commit=False)
        espacio.junta_vecinal = junta
        espacio.creado_por = request.user
        espacio.save()
        messages.success(request, f"Espacio común '{espacio.titulo}' creado.")
    else:
        messages.error(request, "Revisa los datos del espacio común.")
    return redirect("presidente_junta")


@solo_roles("presidente")
def presidente_espacio_estado(request, pk):
    if request.method != "POST":
        return redirect("presidente_junta")
    espacio = get_object_or_404(
        EspacioComun, pk=pk, junta_vecinal=_junta_de(request.user)
    )
    accion = request.POST.get("accion")
    if accion not in ("ocultar", "mostrar"):
        messages.error(request, "Acción inválida.")
    else:
        espacio.visible = accion == "mostrar"
        espacio.save(update_fields=["visible", "actualizado"])
        messages.success(
            request,
            f"Espacio '{espacio.titulo}' "
            f"{'visible' if espacio.visible else 'oculto'}.",
        )
    return redirect("presidente_junta")


@solo_roles("presidente")
def presidente_espacio_eliminar(request, pk):
    if request.method != "POST":
        return redirect("presidente_junta")
    espacio = get_object_or_404(
        EspacioComun, pk=pk, junta_vecinal=_junta_de(request.user)
    )
    if espacio.solicitudes.exists():
        messages.error(
            request,
            "No se puede eliminar un espacio con solicitudes. Ocúltalo en su lugar.",
        )
    else:
        titulo = espacio.titulo
        espacio.delete()
        messages.success(request, f"Espacio '{titulo}' eliminado.")
    return redirect("presidente_junta")


@solo_roles("presidente")
def presidente_solicitudes(request):
    items = [
        presentar_solicitud(s)
        for s in _solicitudes_presidente(request.user).order_by("-fecha_solicitud")
    ]
    items.sort(key=lambda item: item["estado"] != "en_revision")
    return render(
        request, "web/presidente/solicitudes.html", {"solicitudes": items}
    )


@solo_roles("presidente")
def presidente_notificaciones(request):
    notificaciones = list(
        request.user.notificaciones.select_related("solicitud")[:50]
    )
    request.user.notificaciones.filter(leida=False).update(leida=True)
    return render(
        request,
        "web/presidente/notificaciones.html",
        {"notificaciones": notificaciones},
    )


@solo_roles("presidente")
def presidente_resolver(request, pk):
    if request.method != "POST":
        return redirect("presidente_solicitudes")

    solicitud = get_object_or_404(_solicitudes_presidente(request.user), pk=pk)
    accion = request.POST.get("accion")
    if accion not in ("aprobar", "rechazar"):
        messages.error(request, "Acción inválida.")
        return redirect("presidente_solicitudes")

    comentario = request.POST.get("comentario", "").strip()
    try:
        resolver_solicitud(
            solicitud, request.user, accion == "aprobar", comentario
        )
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        if accion == "aprobar":
            tipo_documento = (
                "comprobante" if solicitud.espacio_comun_id else "certificado"
            )
            messages.success(
                request,
                f"Solicitud {solicitud.folio} aprobada. Se envió el {tipo_documento}.",
            )
        else:
            messages.success(request, f"Solicitud {solicitud.folio} rechazada.")
    return redirect("presidente_solicitudes")


def _comuna_admin(usuario):
    if usuario.is_superuser:
        return None
    return usuario.comuna_gestionada


def _juntas_admin(usuario):
    juntas = JuntaVecinal.objects.all()
    comuna = _comuna_admin(usuario)
    if comuna is not None:
        juntas = juntas.filter(comuna=comuna)
    return juntas


def _usuarios_admin(usuario):
    usuarios = Usuario.objects.all()
    comuna = _comuna_admin(usuario)
    if comuna is not None:
        usuarios = usuarios.filter(hogar__junta_vecinal__comuna=comuna)
    return usuarios


def _form_junta(usuario, data=None, instance=None):
    form = JuntaVecinalForm(data, instance=instance)
    comuna = _comuna_admin(usuario)
    if comuna is not None:
        form.fields["comuna"].queryset = Comuna.objects.filter(pk=comuna.pk)
        form.fields["comuna"].initial = comuna
        form.fields["comuna"].disabled = True
    return form


def _juntas_para_panel(juntas=None):
    if juntas is None:
        juntas = JuntaVecinal.objects.all()
    juntas = juntas.select_related("comuna").order_by("nombre")
    filas = []
    sin_presidente = []
    for junta in juntas:
        presidentes = Usuario.objects.filter(
            hogar__junta_vecinal=junta,
            tipo_usuario__nombre__iexact="Presidente",
            is_active=True,
        )
        presidente = presidentes.order_by("first_name", "last_name").first()
        filas.append(
            {
                "id": junta.pk,
                "nombre": junta.nombre,
                "comuna": junta.comuna.nombre,
                "comuna_id": junta.comuna_id,
                "direccion": junta.direccion,
                "rut": junta.rut,
                "email": junta.email,
                "activa": junta.activa,
                "vecinos": Usuario.objects.filter(
                    hogar__junta_vecinal=junta, is_active=True
                ).count(),
                "n_presidentes": presidentes.count(),
                "presidente": (
                    presidente.get_full_name() or presidente.username
                    if presidente
                    else "Sin asignar"
                ),
            }
        )
        if junta.activa and presidente is None:
            sin_presidente.append(junta)
    return filas, sin_presidente


def _contexto_junta_detalle(junta, form_presidente=None):
    vecinos = (
        Usuario.objects.filter(hogar__junta_vecinal=junta)
        .select_related("tipo_usuario", "hogar")
        .order_by("first_name", "last_name")
    )
    presidentes = vecinos.filter(tipo_usuario__nombre__iexact="Presidente")
    espacios = junta.espacios_comunes.select_related("creado_por").all()
    solicitudes = (
        Solicitud.objects.filter(solicitante__hogar__junta_vecinal=junta)
        .select_related("tipo_solicitud", "solicitante", "espacio_comun")
        .order_by("-fecha_solicitud")[:10]
    )
    return {
        "junta": junta,
        "vecinos": vecinos,
        "presidentes": presidentes,
        "espacios": espacios,
        "solicitudes": [presentar_solicitud(s) for s in solicitudes],
        "form_presidente": form_presidente or PresidenteForm(junta=junta),
    }


@solo_roles("administrador")
def admin_inicio(request):
    juntas_admin = _juntas_admin(request.user)
    filas, sin_presidente = _juntas_para_panel(juntas_admin)
    espacios = Solicitud.objects.filter(
        tipo_solicitud__nombre__iexact=ESPACIO_COMUN,
        solicitante__hogar__junta_vecinal__in=juntas_admin,
    )
    contexto = {
        "n_juntas": juntas_admin.count(),
        "n_juntas_activas": juntas_admin.filter(activa=True).count(),
        "n_usuarios": _usuarios_admin(request.user).count(),
        "n_documentos": Documento.objects.filter(
            solicitud__solicitante__hogar__junta_vecinal__in=juntas_admin
        ).count(),
        "n_espacios": espacios.count(),
        "n_en_revision": espacios.filter(estado="pendiente").count(),
        "n_aprobadas": espacios.filter(estado="aprobada").count(),
        "n_rechazadas": espacios.filter(estado="rechazada").count(),
        "juntas": filas,
        "sin_presidente": sin_presidente,
    }
    return render(request, "web/admin_panel/inicio.html", contexto)


@solo_roles("administrador")
def admin_juntas(request):
    filas, _ = _juntas_para_panel(_juntas_admin(request.user))
    return render(request, "web/admin_panel/juntas.html", {"juntas": filas})


@solo_roles("administrador")
def admin_junta_crear(request):
    form = _form_junta(request.user, request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        junta = form.save(commit=False)
        comuna = _comuna_admin(request.user)
        if comuna is not None:
            junta.comuna = comuna
        junta.save()
        messages.success(request, f"Junta '{junta.nombre}' creada.")
        return redirect("admin_junta_detalle", pk=junta.pk)
    return render(
        request,
        "web/admin_panel/junta_form.html",
        {"form": form, "titulo": "Nueva junta de vecinos"},
    )


@solo_roles("administrador")
def admin_junta_editar(request, pk):
    junta = get_object_or_404(_juntas_admin(request.user), pk=pk)
    form = _form_junta(
        request.user,
        request.POST if request.method == "POST" else None,
        instance=junta,
    )
    if request.method == "POST" and form.is_valid():
        junta = form.save(commit=False)
        comuna = _comuna_admin(request.user)
        if comuna is not None:
            junta.comuna = comuna
        junta.save()
        messages.success(request, f"Junta '{junta.nombre}' actualizada.")
        return redirect("admin_junta_detalle", pk=junta.pk)
    return render(
        request,
        "web/admin_panel/junta_form.html",
        {"form": form, "titulo": f"Editar {junta.nombre}", "junta": junta},
    )


@solo_roles("administrador")
def admin_junta_detalle(request, pk):
    junta = get_object_or_404(
        _juntas_admin(request.user).select_related("comuna"), pk=pk
    )
    return render(
        request,
        "web/admin_panel/junta_detalle.html",
        _contexto_junta_detalle(junta),
    )


@solo_roles("administrador")
def admin_junta_estado(request, pk):
    if request.method != "POST":
        return redirect("admin_juntas")
    junta = get_object_or_404(_juntas_admin(request.user), pk=pk)
    accion = request.POST.get("accion")
    if accion not in ("activar", "desactivar"):
        messages.error(request, "Acción inválida.")
    else:
        junta.activa = accion == "activar"
        junta.save(update_fields=["activa", "actualizado"])
        messages.success(
            request,
            f"Junta '{junta.nombre}' "
            f"{'activada' if junta.activa else 'desactivada'}.",
        )
    return redirect("admin_junta_detalle", pk=junta.pk)


@solo_roles("administrador")
def admin_presidente_crear(request, pk):
    junta = get_object_or_404(_juntas_admin(request.user), pk=pk)
    if request.method != "POST":
        return redirect("admin_junta_detalle", pk=pk)
    form = PresidenteForm(request.POST, junta=junta)
    if form.is_valid():
        usuario = form.save()
        messages.success(
            request,
            f"Cuenta PJV de {usuario.get_full_name() or usuario.username} creada.",
        )
        return redirect("admin_junta_detalle", pk=junta.pk)
    messages.error(request, "Revisa los datos de la cuenta PJV.")
    return render(
        request,
        "web/admin_panel/junta_detalle.html",
        _contexto_junta_detalle(junta, form_presidente=form),
    )


@solo_roles("administrador")
def admin_presidente_estado(request, junta_pk, pk):
    if request.method != "POST":
        return redirect("admin_junta_detalle", pk=junta_pk)
    junta = get_object_or_404(_juntas_admin(request.user), pk=junta_pk)
    usuario = get_object_or_404(
        Usuario,
        pk=pk,
        hogar__junta_vecinal=junta,
        tipo_usuario__nombre__iexact="Presidente",
    )
    accion = request.POST.get("accion")
    if accion not in ("revocar", "reactivar"):
        messages.error(request, "Acción inválida.")
    else:
        usuario.is_active = accion == "reactivar"
        usuario.save(update_fields=["is_active"])
        messages.success(
            request,
            f"Cuenta PJV de {usuario.get_full_name() or usuario.username} "
            f"{'revocada' if not usuario.is_active else 'reactivada'}.",
        )
    return redirect("admin_junta_detalle", pk=junta.pk)


@solo_roles("administrador")
def admin_comunas(request):
    comunas_qs = Comuna.objects.all()
    comuna = _comuna_admin(request.user)
    if comuna is not None:
        comunas_qs = comunas_qs.filter(pk=comuna.pk)
    comunas = comunas_qs.annotate(
        n_juntas=Count("juntas"),
        n_activas=Count("juntas", filter=Q(juntas__activa=True)),
    ).order_by("nombre")
    return render(request, "web/admin_panel/comunas.html", {"comunas": comunas})


@solo_roles("administrador")
def admin_comuna_detalle(request, pk):
    comunas_qs = Comuna.objects.all()
    comuna = _comuna_admin(request.user)
    if comuna is not None:
        comunas_qs = comunas_qs.filter(pk=comuna.pk)
    comuna = get_object_or_404(comunas_qs, pk=pk)
    filas, _ = _juntas_para_panel(comuna.juntas.all())
    return render(
        request,
        "web/admin_panel/comuna_detalle.html",
        {"comuna": comuna, "juntas": filas},
    )


@solo_roles("administrador")
def admin_usuarios(request):
    usuarios = [
        {
            "nombre": usuario.get_full_name() or usuario.username,
            "rut": usuario.rut,
            "correo": usuario.email,
            "rol": usuario.rol,
            "activo": usuario.is_active,
            "junta": usuario.hogar.junta_vecinal if usuario.hogar_id else None,
        }
        for usuario in _usuarios_admin(request.user)
        .select_related("hogar__junta_vecinal", "tipo_usuario")
        .order_by("first_name", "last_name")
    ]
    return render(request, "web/admin_panel/usuarios.html", {"usuarios": usuarios})
