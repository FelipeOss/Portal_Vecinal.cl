import shutil
import tempfile
from datetime import time, timedelta
from unittest.mock import patch

from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    Comuna,
    EspacioComun,
    Hogar,
    JuntaVecinal,
    Solicitud,
    TipoDocumento,
    TipoSolicitud,
    TipoUsuario,
    Usuario,
)
from .services import (
    TIPO_MANUAL,
    crear_solicitud_documento,
    crear_solicitud_espacio,
    crear_solicitud_revision,
    resolver_solicitud,
)

MEDIA_PRUEBAS = tempfile.mkdtemp()


@override_settings(
    MEDIA_ROOT=MEDIA_PRUEBAS,
    MAILERS={
        "default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}
    },
)
class DescargaCertificadoTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_PRUEBAS, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        comuna = Comuna.objects.create(
            nombre="Macul", direccion_municipalidad="Los Plátanos 3130"
        )
        cls.comuna = comuna
        junta = JuntaVecinal.objects.create(
            nombre="JV Pruebas", direccion="Calle Uno 123", comuna=comuna
        )
        cls.junta = junta
        hogar = Hogar.objects.create(direccion="Calle Uno 123", junta_vecinal=junta)
        tipo_vecino = TipoUsuario.objects.create(nombre="Vecino")
        cls.tipos_documento = {}
        for nombre in (
            "Certificado de residencia",
            "Certificado de afiliación",
            "Certificado de antigüedad",
            TIPO_MANUAL,
        ):
            cls.tipos_documento[nombre] = TipoDocumento.objects.create(nombre=nombre)
            TipoSolicitud.objects.create(nombre=nombre)
        cls.tipo_documento = cls.tipos_documento["Certificado de residencia"]

        cls.vecino = Usuario.objects.create_user(
            username="111111111",
            rut="111111111",
            email="vecino@test.cl",
            password="demo1234",
            first_name="Ana",
            last_name="Paz",
            tipo_usuario=tipo_vecino,
            hogar=hogar,
        )
        cls.otro_vecino = Usuario.objects.create_user(
            username="222222222",
            rut="222222222",
            email="otro@test.cl",
            password="demo1234",
            first_name="Luis",
            last_name="Soto",
            tipo_usuario=tipo_vecino,
            hogar=hogar,
        )

        tipo_presidente = TipoUsuario.objects.create(nombre="Presidente")
        cls.presidente = Usuario.objects.create_user(
            username="333333333",
            rut="333333333",
            email="presidente@test.cl",
            password="demo1234",
            first_name="Paula",
            last_name="Presi",
            tipo_usuario=tipo_presidente,
            hogar=hogar,
        )

        tipo_admin = TipoUsuario.objects.create(nombre="Administrador")
        cls.admin = Usuario.objects.create_user(
            username="admin@test.cl",
            rut="555555555",
            email="admin@test.cl",
            password="demo1234",
            first_name="Ada",
            last_name="Admin",
            tipo_usuario=tipo_admin,
            is_staff=True,
        )

        cls.espacio = EspacioComun.objects.create(
            junta_vecinal=junta,
            titulo="Sede social",
            contenido="Espacio para reuniones vecinales.",
        )
        cls.espacio_oculto = EspacioComun.objects.create(
            junta_vecinal=junta,
            titulo="Bodega",
            contenido="Espacio oculto.",
            visible=False,
        )

        otra_junta = JuntaVecinal.objects.create(
            nombre="JV Otra", direccion="Calle Dos 456", comuna=comuna
        )
        otro_hogar = Hogar.objects.create(
            direccion="Calle Dos 456", junta_vecinal=otra_junta
        )
        cls.espacio_ajeno = EspacioComun.objects.create(
            junta_vecinal=otra_junta,
            titulo="Sede ajena",
            contenido="Espacio de otra junta.",
        )
        cls.presidente_ajeno = Usuario.objects.create_user(
            username="444444444",
            rut="444444444",
            email="presidente2@test.cl",
            password="demo1234",
            first_name="Rosa",
            last_name="Ajena",
            tipo_usuario=tipo_presidente,
            hogar=otro_hogar,
        )

    def _crear_solicitud(self):
        return crear_solicitud_documento(
            self.vecino, self.tipo_documento, "Trámite bancario"
        )

    def _url_descarga(self, solicitud):
        return reverse("vecino_solicitud_pdf", args=[solicitud.pk])

    def test_descarga_documento_propio(self):
        solicitud, documento = self._crear_solicitud()
        self.client.force_login(self.vecino)

        respuesta = self.client.get(self._url_descarga(solicitud))

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertIn("attachment", respuesta["Content-Disposition"])
        self.assertIn("Certificado", respuesta["Content-Disposition"])
        self.assertTrue(documento.archivo.name.endswith(".pdf"))

    def test_descarga_documento_ajeno_da_404(self):
        solicitud, _ = self._crear_solicitud()
        self.client.force_login(self.otro_vecino)

        respuesta = self.client.get(self._url_descarga(solicitud))

        self.assertEqual(respuesta.status_code, 404)

    def test_descarga_sin_sesion_redirige_al_login(self):
        solicitud, _ = self._crear_solicitud()

        respuesta = self.client.get(self._url_descarga(solicitud))

        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("/login/", respuesta["Location"])

    def test_post_genera_solicitud_lista_y_descarga(self):
        self.client.force_login(self.vecino)

        respuesta = self.client.post(
            reverse("vecino_solicitar"),
            {"tipo": self.tipo_documento.pk, "motivo": "Trámite bancario"},
        )

        solicitud = Solicitud.objects.get(solicitante=self.vecino)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(solicitud.estado, "listo")
        self.assertTrue(solicitud.folio.startswith("SOL-"))
        self.assertEqual(solicitud.documentos.count(), 1)
        self.assertIn("/vecino/solicitudes/", respuesta["Location"])
        self.assertIn(f"descargar={solicitud.pk}", respuesta["Location"])

        listado = self.client.get(respuesta["Location"])
        self.assertEqual(listado.status_code, 200)
        self.assertContains(listado, "<iframe")
        self.assertContains(listado, f"/vecino/solicitudes/{solicitud.pk}/pdf/")

        self.assertEqual(len(mail.outbox), 1)
        enviado = mail.outbox[0]
        self.assertIn(solicitud.folio, enviado.subject)
        self.assertEqual(enviado.to, [self.vecino.email])
        self.assertEqual(len(enviado.attachments), 1)
        nombre, contenido, tipo = enviado.attachments[0]
        self.assertTrue(nombre.endswith(".pdf"))
        self.assertEqual(tipo, "application/pdf")
        self.assertTrue(contenido.startswith(b"%PDF"))

    def test_fallo_de_correo_no_pierde_la_solicitud(self):
        self.client.force_login(self.vecino)

        with patch(
            "aplicaciones.web.views.enviar_certificado_por_email",
            side_effect=RuntimeError("smtp caido"),
        ):
            respuesta = self.client.post(
                reverse("vecino_solicitar"),
                {"tipo": self.tipo_documento.pk, "motivo": "Trámite bancario"},
            )

        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(Solicitud.objects.filter(solicitante=self.vecino).exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_login_no_expone_cuentas_demo(self):
        respuesta = self.client.get(reverse("login"))

        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, "Cuentas de demostración")
        self.assertNotContains(respuesta, "camila.rojas@example.cl")

    def test_detalle_muestra_los_tres_pasos_completos(self):
        solicitud, _ = self._crear_solicitud()
        self.client.force_login(self.vecino)

        respuesta = self.client.get(
            reverse("vecino_solicitud_detalle", args=[solicitud.pk])
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Solicitud registrada")
        self.assertContains(respuesta, "Seguimiento")
        self.assertContains(respuesta, "Documento listo")
        self.assertEqual(respuesta.content.decode().count('class="hecho"'), 3)

    def test_genera_los_tres_certificados(self):
        for nombre, tipo in self.tipos_documento.items():
            solicitud, documento = crear_solicitud_documento(
                self.vecino, tipo, "Trámite de prueba"
            )
            self.assertEqual(solicitud.estado, "listo")
            documento.archivo.open("rb")
            inicio = documento.archivo.read(4)
            documento.archivo.close()
            self.assertEqual(inicio, b"%PDF", f"PDF inválido para {nombre}")

    def test_motivo_vacio_no_crea_solicitud(self):
        self.client.force_login(self.vecino)

        respuesta = self.client.post(
            reverse("vecino_solicitar"),
            {"tipo": self.tipo_documento.pk, "motivo": "   "},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Solicitud.objects.filter(solicitante=self.vecino).exists())

    def test_formulario_muestra_error_y_conserva_tipo_seleccionado(self):
        self.client.force_login(self.vecino)

        respuesta = self.client.post(
            reverse("vecino_solicitar"),
            {"tipo": self.tipo_documento.pk, "motivo": "   "},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Cuéntanos para qué necesitas el certificado.")
        self.assertContains(
            respuesta, f'value="{self.tipo_documento.pk}" checked', html=False
        )

    def test_formulario_conserva_motivo_si_falta_el_tipo(self):
        self.client.force_login(self.vecino)

        respuesta = self.client.post(
            reverse("vecino_solicitar"),
            {"motivo": "Trámite bancario"},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'value="Trámite bancario"', html=False)
        self.assertContains(respuesta, "Este campo es obligatorio.")

    def test_formulario_muestra_error_de_servicio(self):
        self.otro_vecino.hogar = None
        self.otro_vecino.save(update_fields=["hogar"])
        self.client.force_login(self.otro_vecino)

        respuesta = self.client.post(
            reverse("vecino_solicitar"),
            {"tipo": self.tipo_documento.pk, "motivo": "Trámite bancario"},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "no tiene un hogar asignado")

    def test_formulario_muestra_error_si_tipo_no_existe(self):
        self.client.force_login(self.vecino)

        respuesta = self.client.post(
            reverse("vecino_solicitar"),
            {"tipo": 999999, "motivo": "Trámite bancario"},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "opción válida")
        self.assertContains(respuesta, 'value="Trámite bancario"', html=False)

    def test_solicitud_manual_queda_pendiente_y_notifica(self):
        self.client.force_login(self.vecino)

        respuesta = self.client.post(
            reverse("vecino_solicitar"),
            {
                "tipo": self.tipos_documento[TIPO_MANUAL].pk,
                "motivo": "Trámite municipal",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta["Location"], reverse("vecino_solicitudes"))
        solicitud = Solicitud.objects.get(solicitante=self.vecino)
        self.assertEqual(solicitud.estado, "pendiente")
        self.assertFalse(solicitud.documentos.exists())
        self.assertEqual(self.vecino.notificaciones.count(), 1)
        self.assertEqual(self.presidente.notificaciones.count(), 1)
        self.assertEqual(len(mail.outbox), 2)
        for correo in mail.outbox:
            self.assertEqual(correo.attachments, [])

    def test_presidente_aprueba_y_envia_pdf(self):
        solicitud = crear_solicitud_revision(
            self.vecino, self.tipos_documento[TIPO_MANUAL], "Trámite"
        )
        self.client.force_login(self.presidente)

        respuesta = self.client.post(
            reverse("presidente_resolver", args=[solicitud.pk]),
            {"accion": "aprobar"},
        )

        self.assertEqual(respuesta.status_code, 302)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "listo")
        self.assertEqual(solicitud.documentos.count(), 1)
        decision = mail.outbox[-1]
        self.assertEqual(len(decision.attachments), 1)
        self.assertTrue(decision.attachments[0][1].startswith(b"%PDF"))
        self.assertTrue(
            self.vecino.notificaciones.filter(texto__icontains="aprobada").exists()
        )

    def test_presidente_rechaza_con_comentario(self):
        solicitud = crear_solicitud_revision(
            self.vecino, self.tipos_documento[TIPO_MANUAL], "Trámite"
        )
        self.client.force_login(self.presidente)

        respuesta = self.client.post(
            reverse("presidente_resolver", args=[solicitud.pk]),
            {"accion": "rechazar", "comentario": "Falta acreditar domicilio"},
        )

        self.assertEqual(respuesta.status_code, 302)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "rechazada")
        self.assertFalse(solicitud.documentos.exists())
        self.assertEqual(mail.outbox[-1].attachments, [])
        self.assertIn("Falta acreditar domicilio", mail.outbox[-1].body)

    def test_solicitud_ya_revisada_no_se_puede_cambiar(self):
        solicitud = crear_solicitud_revision(
            self.vecino, self.tipos_documento[TIPO_MANUAL], "Trámite"
        )
        resolver_solicitud(solicitud, self.presidente, True)

        with self.assertRaises(ValidationError):
            resolver_solicitud(solicitud, self.presidente, False)

        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "listo")

    def test_presidente_ajeno_no_puede_resolver(self):
        solicitud = crear_solicitud_revision(
            self.vecino, self.tipos_documento[TIPO_MANUAL], "Trámite"
        )
        self.client.force_login(self.presidente_ajeno)

        respuesta = self.client.post(
            reverse("presidente_resolver", args=[solicitud.pk]),
            {"accion": "aprobar"},
        )

        self.assertEqual(respuesta.status_code, 404)

    def test_notificaciones_marcan_como_leidas(self):
        solicitud = crear_solicitud_revision(
            self.vecino, self.tipos_documento[TIPO_MANUAL], "Trámite"
        )

        self.client.force_login(self.vecino)
        respuesta = self.client.get(reverse("vecino_notificaciones"))
        self.assertContains(respuesta, solicitud.folio)
        self.assertFalse(self.vecino.notificaciones.filter(leida=False).exists())

        self.client.force_login(self.presidente)
        respuesta = self.client.get(reverse("presidente_notificaciones"))
        self.assertContains(respuesta, solicitud.folio)
        self.assertFalse(self.presidente.notificaciones.filter(leida=False).exists())

    def _crear_solicitud_espacio(self):
        return crear_solicitud_espacio(
            self.vecino,
            self.espacio,
            timezone.localdate() + timedelta(days=7),
            time(18, 30),
            "Ana Paz",
            "Cumpleaños familiar",
        )

    def test_presidente_crea_espacio_comun(self):
        self.client.force_login(self.presidente)

        respuesta = self.client.post(
            reverse("presidente_espacio_crear"),
            {"titulo": "Multicancha", "contenido": "Cancha para actividades."},
        )

        self.assertEqual(respuesta.status_code, 302)
        espacio = EspacioComun.objects.get(titulo="Multicancha")
        self.assertEqual(espacio.junta_vecinal.nombre, "JV Pruebas")
        self.assertEqual(espacio.creado_por, self.presidente)
        self.assertTrue(espacio.visible)

    def test_pagina_junta_muestra_informacion_y_espacios(self):
        self.client.force_login(self.presidente)

        respuesta = self.client.get(reverse("presidente_junta"))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "JV Pruebas")
        self.assertContains(respuesta, self.espacio.titulo)
        self.assertContains(respuesta, "Ana Paz")

    def test_vecino_no_puede_entrar_a_pagina_de_junta(self):
        self.client.force_login(self.vecino)

        respuesta = self.client.get(reverse("presidente_junta"))

        self.assertEqual(respuesta.status_code, 302)

    def test_vecino_ve_solo_espacios_visibles_de_su_junta(self):
        self.client.force_login(self.vecino)

        respuesta = self.client.get(reverse("vecino_espacios"))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, self.espacio.titulo)
        self.assertNotContains(respuesta, self.espacio_oculto.titulo)
        self.assertNotContains(respuesta, self.espacio_ajeno.titulo)

    def test_vecino_solicita_espacio_y_notifica(self):
        self.client.force_login(self.vecino)
        fecha = timezone.localdate() + timedelta(days=7)

        respuesta = self.client.post(
            reverse("vecino_espacios"),
            {
                "espacio": self.espacio.pk,
                "fecha_uso": fecha.isoformat(),
                "hora_uso": "18:30",
                "responsable": "Ana Paz",
                "justificacion": "Cumpleaños familiar",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        solicitud = Solicitud.objects.get(
            solicitante=self.vecino, espacio_comun=self.espacio
        )
        self.assertEqual(solicitud.estado, "pendiente")
        self.assertEqual(solicitud.fecha_uso, fecha)
        self.assertEqual(solicitud.responsable, "Ana Paz")
        self.assertEqual(self.vecino.notificaciones.count(), 1)
        self.assertEqual(self.presidente.notificaciones.count(), 1)
        self.assertEqual(len(mail.outbox), 2)

    def test_vecino_no_puede_solicitar_espacio_oculto_ni_ajeno(self):
        self.client.force_login(self.vecino)
        fecha = timezone.localdate() + timedelta(days=7)

        for espacio in (self.espacio_oculto, self.espacio_ajeno):
            respuesta = self.client.post(
                reverse("vecino_espacios"),
                {
                    "espacio": espacio.pk,
                    "fecha_uso": fecha.isoformat(),
                    "hora_uso": "18:30",
                    "responsable": "Ana Paz",
                    "justificacion": "Prueba",
                },
            )
            self.assertEqual(respuesta.status_code, 404)
        self.assertFalse(
            Solicitud.objects.filter(solicitante=self.vecino).exists()
        )

    def test_presidente_aprueba_espacio_y_envia_comprobante(self):
        solicitud = self._crear_solicitud_espacio()
        self.client.force_login(self.presidente)

        respuesta = self.client.post(
            reverse("presidente_resolver", args=[solicitud.pk]),
            {"accion": "aprobar", "comentario": "Aprobado por la directiva"},
        )

        self.assertEqual(respuesta.status_code, 302)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "aprobada")
        self.assertEqual(solicitud.documentos.count(), 1)
        decision = mail.outbox[-1]
        self.assertIn("Aprobado por la directiva", decision.body)
        self.assertEqual(len(decision.attachments), 1)
        self.assertTrue(decision.attachments[0][1].startswith(b"%PDF"))
        self.assertTrue(
            self.vecino.notificaciones.filter(texto__icontains="aprobada").exists()
        )

    def test_presidente_rechaza_espacio_sin_comprobante(self):
        solicitud = self._crear_solicitud_espacio()
        self.client.force_login(self.presidente)

        respuesta = self.client.post(
            reverse("presidente_resolver", args=[solicitud.pk]),
            {"accion": "rechazar", "comentario": "No cumple las condiciones"},
        )

        self.assertEqual(respuesta.status_code, 302)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "rechazada")
        self.assertFalse(solicitud.documentos.exists())
        decision = mail.outbox[-1]
        self.assertIn("No cumple las condiciones", decision.body)
        self.assertEqual(decision.attachments, [])

    def test_presidente_ajeno_no_resuelve_espacio(self):
        solicitud = self._crear_solicitud_espacio()
        self.client.force_login(self.presidente_ajeno)

        respuesta = self.client.post(
            reverse("presidente_resolver", args=[solicitud.pk]),
            {"accion": "aprobar"},
        )

        self.assertEqual(respuesta.status_code, 404)

    def test_ocultar_y_eliminar_espacio_sin_solicitudes(self):
        self.client.force_login(self.presidente)

        respuesta = self.client.post(
            reverse("presidente_espacio_estado", args=[self.espacio.pk]),
            {"accion": "ocultar"},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.espacio.refresh_from_db()
        self.assertFalse(self.espacio.visible)

        espacio = EspacioComun.objects.create(
            junta_vecinal=self.espacio.junta_vecinal,
            titulo="Temporal",
            contenido="Sin solicitudes.",
        )
        respuesta = self.client.post(
            reverse("presidente_espacio_eliminar", args=[espacio.pk])
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(EspacioComun.objects.filter(pk=espacio.pk).exists())

    def test_no_elimina_espacio_con_solicitudes(self):
        self._crear_solicitud_espacio()
        self.client.force_login(self.presidente)

        respuesta = self.client.post(
            reverse("presidente_espacio_eliminar", args=[self.espacio.pk])
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(EspacioComun.objects.filter(pk=self.espacio.pk).exists())

    def test_admin_crea_y_edita_junta(self):
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse("admin_junta_crear"),
            {
                "nombre": "JV Nueva",
                "direccion": "Calle Nueva 123",
                "comuna": self.comuna.pk,
                "rut": "666666666",
                "email": "nueva@test.cl",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        junta = JuntaVecinal.objects.get(nombre="JV Nueva")
        self.assertTrue(junta.activa)

        respuesta = self.client.post(
            reverse("admin_junta_editar", args=[junta.pk]),
            {
                "nombre": "JV Nueva Editada",
                "direccion": "Calle Nueva 456",
                "comuna": self.comuna.pk,
                "rut": "666666666",
                "email": "nueva@test.cl",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        junta.refresh_from_db()
        self.assertEqual(junta.nombre, "JV Nueva Editada")
        self.assertEqual(junta.direccion, "Calle Nueva 456")

    def test_admin_desactiva_junta_y_bloquea_acceso(self):
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse("admin_junta_estado", args=[self.junta.pk]),
            {"accion": "desactivar"},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.junta.refresh_from_db()
        self.assertFalse(self.junta.activa)

        self.client.logout()
        respuesta = self.client.post(
            reverse("login"),
            {"correo": self.vecino.email, "clave": self.vecino.rut},
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(respuesta, "inactiva")

        self.client.force_login(self.vecino)
        respuesta = self.client.get(reverse("vecino_inicio"))
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("/login/", respuesta["Location"])

    def test_admin_crea_cuenta_pjv_con_rut_repetido(self):
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse("admin_presidente_crear", args=[self.junta.pk]),
            {
                "nombres": "Nuevo",
                "apellidos": "Presidente",
                "rut": self.vecino.rut,
                "email": "nuevo.pjv@test.cl",
                "nueva_direccion": "Sede de la junta",
                "password1": "ClaveSegura123",
                "password2": "ClaveSegura123",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        usuario = Usuario.objects.get(email="nuevo.pjv@test.cl")
        self.assertTrue(usuario.check_password("ClaveSegura123"))
        self.assertEqual(usuario.rut, self.vecino.rut)
        self.assertEqual(usuario.tipo_usuario.nombre, "Presidente")
        self.assertEqual(usuario.hogar.junta_vecinal, self.junta)
        self.assertTrue(usuario.is_active)
        self.assertEqual(Usuario.objects.filter(rut=self.vecino.rut).count(), 2)

        self.client.logout()
        respuesta = self.client.post(
            reverse("login"),
            {
                "correo": "nuevo.pjv@test.cl",
                "clave": "ClaveSegura123",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("/presidente/", respuesta["Location"])

    def test_admin_revoca_y_reactiva_cuenta_pjv(self):
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse(
                "admin_presidente_estado",
                args=[self.junta.pk, self.presidente.pk],
            ),
            {"accion": "revocar"},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.presidente.refresh_from_db()
        self.assertFalse(self.presidente.is_active)
        self.vecino.refresh_from_db()
        self.assertTrue(self.vecino.is_active)

        respuesta = self.client.post(
            reverse(
                "admin_presidente_estado",
                args=[self.junta.pk, self.presidente.pk],
            ),
            {"accion": "reactivar"},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.presidente.refresh_from_db()
        self.assertTrue(self.presidente.is_active)

    def test_admin_junta_detalle_muestra_datos(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse("admin_junta_detalle", args=[self.junta.pk])
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, self.junta.nombre)
        self.assertContains(respuesta, self.presidente.get_full_name())
        self.assertContains(respuesta, self.espacio.titulo)

    def test_admin_comunas_solo_consulta(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(reverse("admin_comunas"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Macul")

        respuesta = self.client.get(
            reverse("admin_comuna_detalle", args=[self.comuna.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, self.junta.nombre)

    def test_vecino_no_puede_entrar_al_panel_admin(self):
        self.client.force_login(self.vecino)

        respuesta = self.client.get(reverse("admin_inicio"))

        self.assertEqual(respuesta.status_code, 302)

    def test_admin_restringido_solo_ve_su_comuna(self):
        comuna = Comuna.objects.create(nombre="La Florida Test")
        junta = JuntaVecinal.objects.create(
            nombre="JV La Florida Test",
            direccion="Calle Florida 100",
            comuna=comuna,
            rut="777777777",
            email="jvlf@test.cl",
        )
        hogar = Hogar.objects.create(
            direccion="Calle Florida 100", junta_vecinal=junta
        )
        vecino = Usuario.objects.create_user(
            username="vecino.lf@test.cl",
            rut="777777778",
            email="vecino.lf@test.cl",
            password="demo1234",
            first_name="Vecino",
            last_name="Florida",
            tipo_usuario=TipoUsuario.objects.get(nombre="Vecino"),
            hogar=hogar,
        )
        admin = Usuario.objects.create_user(
            username="admin.lf@test.cl",
            rut="777777779",
            email="admin.lf@test.cl",
            password="demo1234",
            first_name="Admin",
            last_name="Florida",
            tipo_usuario=self.admin.tipo_usuario,
            is_staff=True,
            comuna_gestionada=comuna,
        )
        self.client.force_login(admin)

        respuesta = self.client.get(reverse("admin_juntas"))
        self.assertContains(respuesta, junta.nombre)
        self.assertNotContains(respuesta, self.junta.nombre)

        respuesta = self.client.get(
            reverse("admin_junta_detalle", args=[self.junta.pk])
        )
        self.assertEqual(respuesta.status_code, 404)

        respuesta = self.client.get(reverse("admin_comunas"))
        self.assertContains(respuesta, "La Florida Test")
        self.assertNotContains(respuesta, "Macul")

        respuesta = self.client.get(reverse("admin_usuarios"))
        self.assertContains(respuesta, vecino.email)
        self.assertNotContains(respuesta, self.vecino.email)

        respuesta = self.client.post(
            reverse("admin_junta_crear"),
            {
                "nombre": "JV Creada Por Admin Scoped",
                "direccion": "Calle Nueva 999",
                "rut": "777777770",
                "email": "nueva.scoped@test.cl",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        creada = JuntaVecinal.objects.get(nombre="JV Creada Por Admin Scoped")
        self.assertEqual(creada.comuna, comuna)
