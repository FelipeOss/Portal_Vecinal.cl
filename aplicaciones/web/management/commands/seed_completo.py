from datetime import date

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from aplicaciones.web.models import (
    Comuna,
    Hogar,
    JuntaVecinal,
    TipoDocumento,
    TipoSolicitud,
    TipoUsuario,
)

from .seed import (
    COMUNAS,
    JUNTAS as JUNTAS_BASE,
    PASSWORD_DEMO,
    TIPOS_DOCUMENTO,
    TIPOS_SOLICITUD,
    TIPOS_USUARIO,
)

JUNTAS_EXTRA = [
    {
        "nombre": "Junta de Vecinos Los Aromos",
        "direccion": "Los Aromos 1234, Macul",
        "comuna": "Macul",
        "rut": "250000001",
        "email": "losaromos@portalvecinal.cl",
    },
    {
        "nombre": "Junta de Vecinos Nueva Esperanza",
        "direccion": "Nueva Esperanza 456, Macul",
        "comuna": "Macul",
        "rut": "250000002",
        "email": "nuevaesperanza@portalvecinal.cl",
    },
    {
        "nombre": "Junta de Vecinos El Parque",
        "direccion": "El Parque 789, Macul",
        "comuna": "Macul",
        "rut": "250000003",
        "email": "elparque@portalvecinal.cl",
    },
    {
        "nombre": "Junta de Vecinos Santa María",
        "direccion": "Santa María 1010, La Florida",
        "comuna": "La Florida",
        "rut": "250000004",
        "email": "santamaria@portalvecinal.cl",
    },
    {
        "nombre": "Junta de Vecinos Los Castaños",
        "direccion": "Los Castaños 2020, La Florida",
        "comuna": "La Florida",
        "rut": "250000005",
        "email": "loscastanos@portalvecinal.cl",
    },
    {
        "nombre": "Junta de Vecinos El Mirador",
        "direccion": "El Mirador 3030, La Florida",
        "comuna": "La Florida",
        "rut": "250000006",
        "email": "elmirador@portalvecinal.cl",
    },
    {
        "nombre": "Junta de Vecinos Los Nogales",
        "direccion": "Los Nogales 4040, San Joaquín",
        "comuna": "San Joaquín",
        "rut": "250000007",
        "email": "losnogales@portalvecinal.cl",
    },
    {
        "nombre": "Junta de Vecinos San Juan",
        "direccion": "San Juan 5050, San Joaquín",
        "comuna": "San Joaquín",
        "rut": "250000008",
        "email": "sanjuan@portalvecinal.cl",
    },
    {
        "nombre": "Junta de Vecinos La Esperanza",
        "direccion": "La Esperanza 6060, San Joaquín",
        "comuna": "San Joaquín",
        "rut": "250000009",
        "email": "laesperanza@portalvecinal.cl",
    },
]

JUNTAS_DOBLE_PRESIDENTE = {
    "Sede Villa Bancaria Y Santa Elena U.V.17",
    "Junta de Vecinos de la Unidad Vecinal N°13 Trinidad Villa Los Peumos La Florida",
    "Junta de Vecinos N°9",
}

NOMBRES_F = [
    "María",
    "Ana",
    "Carla",
    "Daniela",
    "Fernanda",
    "Valentina",
    "Javiera",
    "Antonia",
    "Sofía",
    "Paula",
    "Rocío",
    "Marcela",
    "Claudia",
    "Patricia",
    "Verónica",
    "Andrea",
    "Carolina",
    "Francisca",
]

NOMBRES_M = [
    "Juan",
    "Pedro",
    "Diego",
    "Matías",
    "Cristóbal",
    "Felipe",
    "Jorge",
    "Luis",
    "Carlos",
    "Andrés",
    "Sebastián",
    "Vicente",
    "Benjamín",
    "Rodrigo",
    "Manuel",
    "Alejandro",
    "Gonzalo",
    "Pablo",
]

APELLIDOS = [
    "González",
    "Muñoz",
    "Rojas",
    "Díaz",
    "Pérez",
    "Soto",
    "Contreras",
    "Silva",
    "Sepúlveda",
    "Morales",
    "Rodríguez",
    "Fuentes",
    "Herrera",
    "Paredes",
    "Guajardo",
    "Lobos",
    "Salas",
    "Medina",
    "Araya",
    "Castillo",
]

VILLA_VECINOS_PLAN = [
    ("F", date(1982, 1, 15)),
    ("F", date(1988, 6, 21)),
    ("F", date(1992, 9, 3)),
    ("F", date(1999, 2, 18)),
    ("M", date(1985, 11, 7)),
    ("F", date(2010, 4, 12)),
    ("F", date(2011, 7, 9)),
    ("F", date(2012, 3, 25)),
    ("F", date(2009, 10, 30)),
    ("M", date(2009, 5, 14)),
    ("M", date(2011, 8, 19)),
]

OTROS_VECINOS_PLAN = [
    ("F", date(1986, 5, 11)),
    ("F", date(1993, 8, 27)),
    ("M", date(1981, 12, 6)),
]

DATOS_CONOCIDOS = {
    "camila.rojas@example.cl": ("F", date(1988, 3, 12)),
    "mi.montero@duocuc.cl": ("M", date(1995, 5, 10)),
    "yer.paredes@profesor.duoc.cl": ("M", date(1990, 12, 9)),
    "miguelangelmonteroyanez@gmail.com": ("M", date(1992, 2, 2)),
    "feli.guajardo@duocuc.cl": ("M", date(2001, 7, 21)),
    "jorge.medina@example.cl": ("M", date(1984, 1, 22)),
    "paula.herrera@example.cl": ("F", date(1987, 11, 4)),
}


class Command(BaseCommand):
    help = (
        "Puebla comunas, 12 juntas, presidentes, administradores por comuna "
        "y vecinos demo de forma idempotente."
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.creados = 0
        self.actualizados = 0
        self.rut_secuencia = 0

    def _rut(self):
        Usuario = get_user_model()
        while True:
            self.rut_secuencia += 1
            rut = str(21_000_000 + self.rut_secuencia)
            if not Usuario.objects.filter(rut=rut).exists():
                return rut

    def _crear_usuario(
        self,
        *,
        email,
        nombres,
        apellidos,
        sexo,
        fecha_nacimiento,
        tipo,
        hogar,
        is_staff=False,
        comuna_gestionada=None,
    ):
        Usuario = get_user_model()
        existente = Usuario.objects.filter(email=email).first()
        if existente is not None:
            return existente

        usuario = Usuario.objects.create_user(
            username=email[:150],
            email=email,
            password=PASSWORD_DEMO,
            rut=self._rut(),
            first_name=nombres,
            last_name=apellidos,
            sexo=sexo,
            fecha_nacimiento=fecha_nacimiento,
            fecha_afiliacion=date(2024, 3, 1),
            tipo_usuario=tipo,
            hogar=hogar,
            is_staff=is_staff,
            comuna_gestionada=comuna_gestionada,
        )
        self.creados += 1
        return usuario

    def _nombre(self, indice, sexo):
        nombres = NOMBRES_F if sexo == "F" else NOMBRES_M
        return nombres[indice % len(nombres)], (
            f"{APELLIDOS[indice % len(APELLIDOS)]} "
            f"{APELLIDOS[(indice * 7) % len(APELLIDOS)]}"
        )

    def _ensure_vecinos(self, junta, indice_junta, sede):
        Usuario = get_user_model()
        tipo_vecino = TipoUsuario.objects.get(nombre="Vecino")
        objetivo = 15 if "Santa Elena" in junta.nombre else 3
        existentes = list(
            Usuario.objects.filter(
                hogar__junta_vecinal=junta,
                tipo_usuario__nombre__iexact="Vecino",
                is_active=True,
            )
        )
        faltan = max(0, objetivo - len(existentes))
        plan = VILLA_VECINOS_PLAN if objetivo == 15 else OTROS_VECINOS_PLAN

        for i in range(faltan):
            sexo, nacimiento = plan[i % len(plan)]
            nombres, apellidos = self._nombre(indice_junta * 20 + i, sexo)
            hogar, _ = Hogar.objects.get_or_create(
                junta_vecinal=junta,
                direccion=f"Pasaje Vecinal {indice_junta + 1}-{i + 1}, {junta.comuna.nombre}",
            )
            self._crear_usuario(
                email=f"vecino_{indice_junta + 1}_{i + 1}@portalvecinal.cl",
                nombres=nombres,
                apellidos=apellidos,
                sexo=sexo,
                fecha_nacimiento=nacimiento,
                tipo=tipo_vecino,
                hogar=hogar,
            )

    def _ensure_presidentes(self, junta, indice_junta, sede):
        Usuario = get_user_model()
        tipo_presidente = TipoUsuario.objects.get(nombre="Presidente")
        objetivo = 2 if junta.nombre in JUNTAS_DOBLE_PRESIDENTE else 1
        existentes = list(
            Usuario.objects.filter(
                hogar__junta_vecinal=junta,
                tipo_usuario__nombre__iexact="Presidente",
            ).order_by("pk")
        )
        activos = [p for p in existentes if p.is_active]

        for presidente in existentes:
            if len(activos) >= objetivo:
                break
            if not presidente.is_active:
                presidente.is_active = True
                presidente.save(update_fields=["is_active"])
                activos.append(presidente)
                self.actualizados += 1

        numero = len(existentes)
        while len(activos) < objetivo:
            numero += 1
            sexo = "F" if numero % 2 == 0 else "M"
            nombres, apellidos = self._nombre(indice_junta * 20 + numero, sexo)
            usuario = self._crear_usuario(
                email=(
                    f"pjv_{indice_junta + 1}_{numero}@portalvecinal.cl"
                ),
                nombres=nombres,
                apellidos=apellidos,
                sexo=sexo,
                fecha_nacimiento=date(1980, 1, 1).replace(
                    year=1980 + (numero % 15)
                ),
                tipo=tipo_presidente,
                hogar=sede,
            )
            activos.append(usuario)

    def _ensure_admin(self, email, comuna, nombres, apellidos, sexo, nacimiento):
        Usuario = get_user_model()
        tipo_admin = TipoUsuario.objects.get(nombre="Administrador")
        usuario = Usuario.objects.filter(email=email).first()
        if usuario is None:
            self._crear_usuario(
                email=email,
                nombres=nombres,
                apellidos=apellidos,
                sexo=sexo,
                fecha_nacimiento=nacimiento,
                tipo=tipo_admin,
                hogar=None,
                is_staff=True,
                comuna_gestionada=comuna,
            )
            return

        cambios = []
        if usuario.tipo_usuario_id != tipo_admin.pk:
            usuario.tipo_usuario = tipo_admin
            cambios.append("tipo_usuario")
        if not usuario.is_staff:
            usuario.is_staff = True
            cambios.append("is_staff")
        if not usuario.is_active:
            usuario.is_active = True
            cambios.append("is_active")
        if usuario.comuna_gestionada_id != comuna.pk:
            usuario.comuna_gestionada = comuna
            cambios.append("comuna_gestionada")
        if cambios:
            usuario.save(update_fields=cambios)
            self.actualizados += 1

    @transaction.atomic
    def handle(self, *args, **options):
        Usuario = get_user_model()

        tipos_usuario = {
            nombre: TipoUsuario.objects.get_or_create(nombre=nombre)[0]
            for nombre in TIPOS_USUARIO
        }
        for nombre in TIPOS_DOCUMENTO:
            TipoDocumento.objects.get_or_create(nombre=nombre)
        for nombre in TIPOS_SOLICITUD:
            TipoSolicitud.objects.get_or_create(nombre=nombre)

        comunas = {
            nombre: Comuna.objects.get_or_create(
                nombre=nombre,
                defaults={"direccion_municipalidad": direccion},
            )[0]
            for nombre, direccion in COMUNAS.items()
        }

        juntas = {}
        for data in JUNTAS_BASE + JUNTAS_EXTRA:
            junta, created = JuntaVecinal.objects.get_or_create(
                nombre=data["nombre"],
                defaults={
                    "direccion": data["direccion"],
                    "comuna": comunas[data["comuna"]],
                    "rut": data["rut"],
                    "email": data["email"],
                    "activa": True,
                },
            )
            juntas[data["nombre"]] = junta
            if created:
                self.creados += 1

        for email, (sexo, nacimiento) in DATOS_CONOCIDOS.items():
            actualizados = Usuario.objects.filter(email=email).update(
                sexo=sexo, fecha_nacimiento=nacimiento
            )
            self.actualizados += actualizados

        for indice, data in enumerate(JUNTAS_BASE + JUNTAS_EXTRA):
            junta = juntas[data["nombre"]]
            sede, _ = Hogar.objects.get_or_create(
                junta_vecinal=junta, direccion="Sede de la junta"
            )
            self._ensure_vecinos(junta, indice, sede)
            self._ensure_presidentes(junta, indice, sede)

        self._ensure_admin(
            "paula.herrera@example.cl",
            comunas["Macul"],
            "Paula",
            "Herrera Soto",
            "F",
            date(1987, 11, 4),
        )
        self._ensure_admin(
            "admin.laflorida@portalvecinal.cl",
            comunas["La Florida"],
            "Andrea",
            "Rojas Muñoz",
            "F",
            date(1985, 6, 17),
        )
        self._ensure_admin(
            "admin.sanjoaquin@portalvecinal.cl",
            comunas["San Joaquín"],
            "Ricardo",
            "Soto Fuentes",
            "M",
            date(1983, 9, 28),
        )

        total_usuarios = Usuario.objects.count()
        total_juntas = JuntaVecinal.objects.count()
        self.stdout.write(
            self.style.SUCCESS(
                f"Población lista: {total_juntas} juntas, "
                f"{total_usuarios} usuarios. "
                f"Creados ahora: {self.creados}; actualizados: {self.actualizados}."
            )
        )
