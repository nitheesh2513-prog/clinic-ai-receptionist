"""Structured intent classification for Clinic AI Receptionist."""

import re
from dataclasses import dataclass
from enum import Enum


class ReceptionistIntent(str, Enum):
    """Supported Phase 3 receptionist intents."""

    GREETING = "GREETING"
    GENERAL_ENQUIRY = "GENERAL_ENQUIRY"
    CLINIC_TIMINGS = "CLINIC_TIMINGS"
    LOCATION_ENQUIRY = "LOCATION_ENQUIRY"
    DOCTOR_ENQUIRY = "DOCTOR_ENQUIRY"
    APPOINTMENT_REQUEST = "APPOINTMENT_REQUEST"
    APPOINTMENT_RESCHEDULE_REQUEST = "APPOINTMENT_RESCHEDULE_REQUEST"
    APPOINTMENT_CANCELLATION_REQUEST = "APPOINTMENT_CANCELLATION_REQUEST"
    DOCTOR_SELECTION = "DOCTOR_SELECTION"
    SPECIALITY_SELECTION = "SPECIALITY_SELECTION"
    AVAILABILITY_CHECK = "AVAILABILITY_CHECK"
    SLOT_SELECTION = "SLOT_SELECTION"
    PATIENT_DETAILS_COLLECTION = "PATIENT_DETAILS_COLLECTION"
    BOOKING_CONFIRMATION = "BOOKING_CONFIRMATION"
    BOOKING_SUCCESS = "BOOKING_SUCCESS"
    BOOKING_FAILURE = "BOOKING_FAILURE"
    NO_AVAILABLE_SLOTS = "NO_AVAILABLE_SLOTS"
    PATIENT_REGISTRATION = "PATIENT_REGISTRATION"
    PATIENT_LOOKUP = "PATIENT_LOOKUP"
    PATIENT_PROFILE_UPDATE = "PATIENT_PROFILE_UPDATE"
    PATIENT_APPOINTMENT_HISTORY = "PATIENT_APPOINTMENT_HISTORY"
    UPCOMING_APPOINTMENTS = "UPCOMING_APPOINTMENTS"
    EXISTING_PATIENT_BOOKING = "EXISTING_PATIENT_BOOKING"
    COMPLAINT = "COMPLAINT"
    MEDICAL_QUESTION = "MEDICAL_QUESTION"
    EMERGENCY_INDICATOR = "EMERGENCY_INDICATOR"
    HUMAN_HANDOFF = "HUMAN_HANDOFF"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class IntentClassification:
    """Result of intent classification for an incoming utterance."""

    intent: ReceptionistIntent
    confidence: float
    requires_escalation: bool
    is_emergency: bool
    is_medical_safety_triggered: bool
    detected_language: str


_EMERGENCY_PATTERNS = re.compile(
    r"\b(chest pain|heart attack|can'?t breathe|breathing difficulty|shortness of breath|"
    r"unconscious|fainted|severe bleeding|heavy bleeding|stroke|seizure|suicide|overdose|"
    r"emergency|ambulance)\b|நெஞ்சு வலி|மூச்சு திணறல்|மயக்கம்|அவசரம்",
    re.IGNORECASE,
)

_HANDOFF_PATTERNS = re.compile(
    r"\b(human|representative|agent|staff|receptionist|manager|transfer|connect me|"
    r"speak to someone|talk to a person)\b|மனிதர்|ஸ்டாப்|பேசணும்",
    re.IGNORECASE,
)

_MEDICAL_PATTERNS = re.compile(
    r"\b(diagnos|prescri|medicine|tablet|pill|dosage|antibiotic|symptom|fever|"
    r"blood report|lab report|x-ray|scan|treatment|cure|painkiller|side effect)\b|"
    r"மருந்து|மாத்திரை|காய்ச்சல்|ரிப்போர்ட்|சிகிச்சை",
    re.IGNORECASE,
)

_RESCHEDULE_PATTERNS = re.compile(
    r"\b(reschedule|postpone|change.*appointment|move.*appointment|shift.*slot)\b|"
    r"மாத்தணும்|நேரம் மாற்ற",
    re.IGNORECASE,
)

_CANCEL_PATTERNS = re.compile(
    r"\b(cancel.*appointment|cancel booking|drop.*appointment|cancel panna)\b|"
    r"ரத்து|கேன்சல்",
    re.IGNORECASE,
)

_APPOINTMENT_PATTERNS = re.compile(
    r"\b(appointment|book|booking|slot|consult|consultation|visit|schedule)\b|"
    r"அப்பாயின்ட்மென்ட்|முன்பதிவு|புக்",
    re.IGNORECASE,
)

_TIMINGS_PATTERNS = re.compile(
    r"\b(timing|timings|open|close|hours|working hours|when are you open)\b|நேரம்|எப்போது",
    re.IGNORECASE,
)

_LOCATION_PATTERNS = re.compile(
    r"\b(location|address|where is|directions|landmark|map)\b|முகவரி|எங்கே",
    re.IGNORECASE,
)

_DOCTOR_PATTERNS = re.compile(
    r"\b(doctors?|specialists?|physicians?|cardiologists?|dermatologists?|pediatricians?|ent)\b|"
    r"டாக்டர்|மருத்துவர்",
    re.IGNORECASE,
)

_COMPLAINT_PATTERNS = re.compile(
    r"\b(complaint|bad service|rude|waiting too long|angry|upset|worst|issue with)\b|"
    r"புகார்|கோபம்",
    re.IGNORECASE,
)

_GREETING_PATTERNS = re.compile(
    r"^\s*(hi|hello|hey|good morning|good afternoon|good evening|vanakkam|namaste|வணக்கம்)\b",
    re.IGNORECASE,
)

_GENERAL_ENQUIRY_PATTERNS = re.compile(
    r"\b(info|information|details|enquiry|inquiry|services|help|fees|cost)\b|விவரம்|உதவி",
    re.IGNORECASE,
)

_TAMIL_SCRIPT_RE = re.compile(r"[\u0B80-\u0BFF]")
_TANGLISH_HINTS_RE = re.compile(
    r"\b(vanakkam|unga|ungalukku|enga|epdi|eppadi|pannalaam|venum|irukku|illa|naan|sollunga)\b",
    re.IGNORECASE,
)


def detect_language_style(text: str, default_language: str = "ta-en") -> str:
    """Heuristically detect Tamil script ('ta'), Tanglish ('ta-en'), or English ('en')."""
    if _TAMIL_SCRIPT_RE.search(text):
        return "ta"
    if _TANGLISH_HINTS_RE.search(text):
        return "ta-en"
    if re.search(r"[a-zA-Z]", text):
        return "en"
    return default_language


def classify_intent(text: str, language_hint: str | None = None) -> IntentClassification:
    """Classify a caller utterance into a structured ReceptionistIntent."""
    detected_lang = language_hint or detect_language_style(text)

    if _EMERGENCY_PATTERNS.search(text):
        return IntentClassification(
            intent=ReceptionistIntent.EMERGENCY_INDICATOR,
            confidence=0.95,
            requires_escalation=True,
            is_emergency=True,
            is_medical_safety_triggered=True,
            detected_language=detected_lang,
        )

    if _HANDOFF_PATTERNS.search(text):
        return IntentClassification(
            intent=ReceptionistIntent.HUMAN_HANDOFF,
            confidence=0.9,
            requires_escalation=True,
            is_emergency=False,
            is_medical_safety_triggered=False,
            detected_language=detected_lang,
        )

    if _MEDICAL_PATTERNS.search(text):
        return IntentClassification(
            intent=ReceptionistIntent.MEDICAL_QUESTION,
            confidence=0.88,
            requires_escalation=True,
            is_emergency=False,
            is_medical_safety_triggered=True,
            detected_language=detected_lang,
        )

    if _RESCHEDULE_PATTERNS.search(text):
        return IntentClassification(
            intent=ReceptionistIntent.APPOINTMENT_RESCHEDULE_REQUEST,
            confidence=0.85,
            requires_escalation=False,
            is_emergency=False,
            is_medical_safety_triggered=False,
            detected_language=detected_lang,
        )

    if _CANCEL_PATTERNS.search(text):
        return IntentClassification(
            intent=ReceptionistIntent.APPOINTMENT_CANCELLATION_REQUEST,
            confidence=0.85,
            requires_escalation=False,
            is_emergency=False,
            is_medical_safety_triggered=False,
            detected_language=detected_lang,
        )

    if _APPOINTMENT_PATTERNS.search(text):
        return IntentClassification(
            intent=ReceptionistIntent.APPOINTMENT_REQUEST,
            confidence=0.85,
            requires_escalation=False,
            is_emergency=False,
            is_medical_safety_triggered=False,
            detected_language=detected_lang,
        )

    if _TIMINGS_PATTERNS.search(text):
        return IntentClassification(
            intent=ReceptionistIntent.CLINIC_TIMINGS,
            confidence=0.85,
            requires_escalation=False,
            is_emergency=False,
            is_medical_safety_triggered=False,
            detected_language=detected_lang,
        )

    if _LOCATION_PATTERNS.search(text):
        return IntentClassification(
            intent=ReceptionistIntent.LOCATION_ENQUIRY,
            confidence=0.85,
            requires_escalation=False,
            is_emergency=False,
            is_medical_safety_triggered=False,
            detected_language=detected_lang,
        )

    if _DOCTOR_PATTERNS.search(text):
        return IntentClassification(
            intent=ReceptionistIntent.DOCTOR_ENQUIRY,
            confidence=0.8,
            requires_escalation=False,
            is_emergency=False,
            is_medical_safety_triggered=False,
            detected_language=detected_lang,
        )

    if _COMPLAINT_PATTERNS.search(text):
        return IntentClassification(
            intent=ReceptionistIntent.COMPLAINT,
            confidence=0.82,
            requires_escalation=True,
            is_emergency=False,
            is_medical_safety_triggered=False,
            detected_language=detected_lang,
        )

    if _GREETING_PATTERNS.search(text):
        return IntentClassification(
            intent=ReceptionistIntent.GREETING,
            confidence=0.9,
            requires_escalation=False,
            is_emergency=False,
            is_medical_safety_triggered=False,
            detected_language=detected_lang,
        )

    if _GENERAL_ENQUIRY_PATTERNS.search(text):
        return IntentClassification(
            intent=ReceptionistIntent.GENERAL_ENQUIRY,
            confidence=0.75,
            requires_escalation=False,
            is_emergency=False,
            is_medical_safety_triggered=False,
            detected_language=detected_lang,
        )

    return IntentClassification(
        intent=ReceptionistIntent.UNKNOWN,
        confidence=0.4,
        requires_escalation=False,
        is_emergency=False,
        is_medical_safety_triggered=False,
        detected_language=detected_lang,
    )
