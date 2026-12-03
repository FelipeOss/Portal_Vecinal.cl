from django.urls import path

from . import views

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("login/", views.login_view, name="login"),
    path("salir/", views.salir, name="salir"),
    path("vecino/", views.vecino_inicio, name="vecino_inicio"),
    path("vecino/solicitar/", views.vecino_solicitar, name="vecino_solicitar"),
    path("vecino/solicitudes/", views.vecino_solicitudes, name="vecino_solicitudes"),
    path("vecino/espacios/", views.vecino_espacios, name="vecino_espacios"),
    path(
        "vecino/solicitudes/<int:pk>/",
        views.vecino_solicitud_detalle,
        name="vecino_solicitud_detalle",
    ),
    path(
        "vecino/solicitudes/<int:pk>/pdf/",
        views.vecino_solicitud_pdf,
        name="vecino_solicitud_pdf",
    ),
    path(
        "vecino/notificaciones/",
        views.vecino_notificaciones,
        name="vecino_notificaciones",
    ),
    path("presidente/", views.presidente_inicio, name="presidente_inicio"),
    path("presidente/junta/", views.presidente_junta, name="presidente_junta"),
    path(
        "presidente/espacios/crear/",
        views.presidente_espacio_crear,
        name="presidente_espacio_crear",
    ),
    path(
        "presidente/espacios/<int:pk>/estado/",
        views.presidente_espacio_estado,
        name="presidente_espacio_estado",
    ),
    path(
        "presidente/espacios/<int:pk>/eliminar/",
        views.presidente_espacio_eliminar,
        name="presidente_espacio_eliminar",
    ),
    path(
        "presidente/solicitudes/",
        views.presidente_solicitudes,
        name="presidente_solicitudes",
    ),
    path(
        "presidente/solicitudes/<int:pk>/resolver/",
        views.presidente_resolver,
        name="presidente_resolver",
    ),
    path(
        "presidente/notificaciones/",
        views.presidente_notificaciones,
        name="presidente_notificaciones",
    ),
    path("panel/", views.admin_inicio, name="admin_inicio"),
    path("panel/juntas/", views.admin_juntas, name="admin_juntas"),
    path(
        "panel/juntas/nueva/",
        views.admin_junta_crear,
        name="admin_junta_crear",
    ),
    path(
        "panel/juntas/<int:pk>/",
        views.admin_junta_detalle,
        name="admin_junta_detalle",
    ),
    path(
        "panel/juntas/<int:pk>/editar/",
        views.admin_junta_editar,
        name="admin_junta_editar",
    ),
    path(
        "panel/juntas/<int:pk>/estado/",
        views.admin_junta_estado,
        name="admin_junta_estado",
    ),
    path(
        "panel/juntas/<int:pk>/presidentes/crear/",
        views.admin_presidente_crear,
        name="admin_presidente_crear",
    ),
    path(
        "panel/juntas/<int:junta_pk>/presidentes/<int:pk>/estado/",
        views.admin_presidente_estado,
        name="admin_presidente_estado",
    ),
    path("panel/comunas/", views.admin_comunas, name="admin_comunas"),
    path(
        "panel/comunas/<int:pk>/",
        views.admin_comuna_detalle,
        name="admin_comuna_detalle",
    ),
    path("panel/usuarios/", views.admin_usuarios, name="admin_usuarios"),
]
