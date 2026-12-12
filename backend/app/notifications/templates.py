"""Configurable multilingual message templates for clinic notifications."""

from app.schemas.notification import NotificationType, TemplateLanguage

_DEFAULT_TEMPLATES: dict[TemplateLanguage, dict[NotificationType, str]] = {
    "en": {
        "APPOINTMENT_CONFIRMATION": (
            "Hello {patient_name}, your appointment at {clinic_name} with {doctor_name} "
            "is confirmed for {appointment_date} at {appointment_time}. Thank you. Reply STOP to opt out."
        ),
        "APPOINTMENT_REMINDER_24H": (
            "Reminder: Your appointment at {clinic_name} is scheduled for tomorrow at "
            "{appointment_time}. Please contact the clinic if you need assistance. Reply STOP to opt out."
        ),
        "APPOINTMENT_REMINDER_2H": (
            "Your appointment at {clinic_name} is coming up at {appointment_time}. "
            "We look forward to seeing you. Reply STOP to opt out."
        ),
        "APPOINTMENT_CANCELLED": (
            "Hello {patient_name}, your appointment at {clinic_name} on {appointment_date} "
            "at {appointment_time} has been cancelled. Reply STOP to opt out."
        ),
    },
    "ta-en": {
        "APPOINTMENT_CONFIRMATION": (
            "Vanakkam {patient_name}, {clinic_name}-la {doctor_name} kooda unga appointment "
            "{appointment_date} {appointment_time}-ku confirm aayiduchu. Nandri. Opt-out-ku STOP anuppunga."
        ),
        "APPOINTMENT_REMINDER_24H": (
            "Reminder: {clinic_name}-la unga appointment naalaikku {appointment_time}-ku irukku. "
            "Udhavi venumna clinic-ku call pannunga. Opt-out-ku STOP anuppunga."
        ),
        "APPOINTMENT_REMINDER_2H": (
            "{clinic_name}-la unga appointment inniku {appointment_time}-ku varudhu. "
            "Opt-out-ku STOP anuppunga."
        ),
        "APPOINTMENT_CANCELLED": (
            "Vanakkam {patient_name}, {clinic_name}-la {appointment_date} {appointment_time} "
            "appointment cancel panniyachu. Opt-out-ku STOP anuppunga."
        ),
    },
    "ta": {
        "APPOINTMENT_CONFIRMATION": (
            "வணக்கம் {patient_name}, {clinic_name} மருத்துவமனையில் {doctor_name} உடன் "
            "{appointment_date} {appointment_time} மணிக்கு உங்கள் முன்பதிவு உறுதி செய்யப்பட்டது."
        ),
        "APPOINTMENT_REMINDER_24H": (
            "நினைவூட்டல்: {clinic_name} மருத்துவமனையில் நாளை {appointment_time} மணிக்கு உங்கள் சந்திப்பு உள்ளது."
        ),
        "APPOINTMENT_REMINDER_2H": (
            "{clinic_name} மருத்துவமனையில் இன்று {appointment_time} மணிக்கு உங்கள் சந்திப்பு உள்ளது."
        ),
        "APPOINTMENT_CANCELLED": (
            "வணக்கம் {patient_name}, {clinic_name} மருத்துவமனையில் {appointment_date} {appointment_time} "
            "மணிக்கான உங்கள் சந்திப்பு ரத்து செய்யப்பட்டது."
        ),
    },
}


def render_notification_message(
    notification_type: NotificationType,
    *,
    language: TemplateLanguage = "en",
    custom_templates: dict[str, str] | None = None,
    patient_name: str,
    clinic_name: str,
    doctor_name: str,
    appointment_date: str,
    appointment_time: str,
) -> str:
    """Render a notification message using clinic overrides or default templates."""
    template: str | None = None
    if custom_templates and notification_type in custom_templates:
        template = custom_templates[notification_type]
    if not template:
        lang_map = _DEFAULT_TEMPLATES.get(language, _DEFAULT_TEMPLATES["en"])
        template = lang_map[notification_type]

    return template.format(
        patient_name=patient_name,
        clinic_name=clinic_name,
        doctor_name=doctor_name,
        appointment_date=appointment_date,
        appointment_time=appointment_time,
    )
