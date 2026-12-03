from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import (
    EspacioComun,
    Hogar,
    JuntaVecinal,
    TipoDocumento,
    TipoUsuario,
    Usuario,
)
from .services import TIPO_MANUAL
from .utils import normalizar_rut

TIPOS_HABILITADOS = [
    "Certificado de residencia",
    "Certificado de afiliación",
    "Certificado de antigüedad",
    TIPO_MANUAL,
]


class SolicitudDocumentoForm(forms.Form):
    tipo = forms.ModelChoiceField(queryset=TipoDocumento.objects.none())
    motivo = forms.CharField(max_length=120, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tipo"].queryset = TipoDocumento.objects.filter(
            activo=True, nombre__in=TIPOS_HABILITADOS
        )

    def clean_motivo(self):
        motivo = self.cleaned_data["motivo"].strip()
        if not motivo:
            raise ValidationError("Cuéntanos para qué necesitas el certificado.")
        return motivo


class EspacioComunForm(forms.ModelForm):
    class Meta:
        model = EspacioComun
        fields = ["titulo", "contenido"]
        widgets = {
            "titulo": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Ej: Sede social"}
            ),
            "contenido": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 5,
                    "placeholder": "Describe el espacio, su ubicación y condiciones de uso.",
                }
            ),
        }


class SolicitudEspacioForm(forms.Form):
    espacio = forms.IntegerField(widget=forms.HiddenInput)
    fecha_uso = forms.DateField(
        label="Fecha",
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
    )
    hora_uso = forms.TimeField(
        label="Hora",
        widget=forms.TimeInput(attrs={"type": "time", "class": "form-control"}),
    )
    responsable = forms.CharField(
        label="Nombre del responsable",
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    justificacion = forms.CharField(
        label="Justificación",
        max_length=500,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Cuéntanos para qué usarás el espacio.",
            }
        ),
    )

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        if usuario is not None:
            self.fields["responsable"].initial = (
                usuario.get_full_name() or usuario.username
            )

    def clean_fecha_uso(self):
        fecha = self.cleaned_data["fecha_uso"]
        if fecha < timezone.localdate():
            raise ValidationError("La fecha no puede ser anterior a hoy.")
        return fecha

    def clean_justificacion(self):
        justificacion = self.cleaned_data["justificacion"].strip()
        if not justificacion:
            raise ValidationError("Debes justificar la solicitud del espacio.")
        return justificacion


class JuntaVecinalForm(forms.ModelForm):
    class Meta:
        model = JuntaVecinal
        fields = ["nombre", "direccion", "comuna", "rut", "email"]
        widgets = {
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "direccion": forms.TextInput(attrs={"class": "form-control"}),
            "comuna": forms.Select(attrs={"class": "form-select"}),
            "rut": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
        }


class PresidenteForm(forms.Form):
    nombres = forms.CharField(
        max_length=150, widget=forms.TextInput(attrs={"class": "form-control"})
    )
    apellidos = forms.CharField(
        max_length=150, widget=forms.TextInput(attrs={"class": "form-control"})
    )
    rut = forms.CharField(
        max_length=12,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Ej: 12.345.678-5"}
        ),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"class": "form-control"})
    )
    hogar = forms.ModelChoiceField(
        queryset=Hogar.objects.none(),
        required=False,
        label="Hogar existente",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    nueva_direccion = forms.CharField(
        required=False,
        label="O crear dirección",
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Ej: Sede de la junta"}
        ),
    )
    password1 = forms.CharField(
        label="Contraseña",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    password2 = forms.CharField(
        label="Repetir contraseña",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )

    def __init__(self, *args, junta=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.junta = junta
        if junta is not None:
            self.fields["hogar"].queryset = Hogar.objects.filter(
                junta_vecinal=junta
            ).order_by("direccion")

    def clean_rut(self):
        rut = normalizar_rut(self.cleaned_data["rut"])
        if not rut:
            raise ValidationError("Ingresa el RUT del presidente.")
        return rut

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Usuario.objects.filter(email__iexact=email).exists():
            raise ValidationError("Ya existe una cuenta con ese correo.")
        return email

    def clean(self):
        datos = super().clean()
        password1 = datos.get("password1")
        password2 = datos.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "Las contraseñas no coinciden.")
        if password1:
            validate_password(password1)
        if datos.get("hogar") and datos.get("nueva_direccion"):
            raise ValidationError(
                "Elige un hogar existente o crea una dirección nueva, no ambas."
            )
        return datos

    def save(self):
        if self.junta is None:
            raise ValidationError("La cuenta PJV debe pertenecer a una junta.")
        hogar = self.cleaned_data.get("hogar")
        direccion = self.cleaned_data.get("nueva_direccion", "").strip()
        if direccion:
            hogar, _ = Hogar.objects.get_or_create(
                junta_vecinal=self.junta, direccion=direccion
            )
        elif hogar is None:
            hogar, _ = Hogar.objects.get_or_create(
                junta_vecinal=self.junta, direccion="Sede de la junta"
            )

        tipo, _ = TipoUsuario.objects.get_or_create(
            nombre="Presidente", defaults={"activo": True}
        )
        if not tipo.activo:
            tipo.activo = True
            tipo.save(update_fields=["activo"])

        email = self.cleaned_data["email"]
        return Usuario.objects.create_user(
            username=email[:150],
            email=email,
            password=self.cleaned_data["password1"],
            rut=self.cleaned_data["rut"],
            first_name=self.cleaned_data["nombres"],
            last_name=self.cleaned_data["apellidos"],
            tipo_usuario=tipo,
            hogar=hogar,
        )
