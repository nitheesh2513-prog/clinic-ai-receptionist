"""Safe, allowlisted tool-calling foundation for clinic and appointment operations."""

from dataclasses import dataclass
from datetime import date
from typing import Any, Awaitable, Callable, Literal

from pydantic import BaseModel, Field, ValidationError

from app.core.exceptions import AppError, ToolExecutionError
from app.integrations.llm.base import LLMToolDefinition
from app.schemas.appointment import AppointmentCreateRequest
from app.schemas.patient import (
    PatientCreateRequest,
    PatientGender,
    PatientUpdateRequest,
)
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService
from app.services.clinic_knowledge_service import ClinicKnowledgeService
from app.services.patient_service import PatientService


class CapabilitiesInput(BaseModel):
    """Validated input schema for the harmless Phase 3 verification tool."""

    topic: str = Field(default="general", min_length=1, max_length=64)


class CheckDoctorsInput(BaseModel):
    """Validated input schema for check_doctors tool."""

    clinic_id: str = Field(..., min_length=1, max_length=64)
    speciality: str | None = Field(default=None, max_length=120)
    doctor_name: str | None = Field(default=None, max_length=120)


class CheckAvailabilityInput(BaseModel):
    """Validated input schema for check_availability tool."""

    clinic_id: str = Field(..., min_length=1, max_length=64)
    doctor_id: str = Field(..., min_length=1, max_length=64)
    requested_date: date


class BookAppointmentInput(BaseModel):
    """Validated input schema for book_appointment tool."""

    clinic_id: str = Field(..., min_length=1, max_length=64)
    doctor_id: str = Field(..., min_length=1, max_length=64)
    patient_id: str | None = Field(default=None, min_length=1, max_length=64)
    patient_name: str = Field(..., min_length=2, max_length=120)
    patient_phone: str = Field(..., min_length=7, max_length=20)
    appointment_date: date
    start_time: str = Field(..., pattern=r"^\d{2}:\d{2}$")
    reason_for_visit: str | None = Field(default=None, max_length=300)


class RegisterPatientInput(BaseModel):
    """Validated input schema for register_patient tool."""

    clinic_id: str = Field(..., min_length=1, max_length=64)
    patient_name: str = Field(..., min_length=2, max_length=120)
    phone_number: str = Field(..., min_length=7, max_length=24)
    email: str | None = Field(default=None, max_length=160)
    date_of_birth: date | None = None
    gender: PatientGender | None = None


class SearchPatientInput(BaseModel):
    """Validated input schema for search_patient tool."""

    clinic_id: str = Field(..., min_length=1, max_length=64)
    search_type: Literal["patient_id", "phone_number", "patient_name"]
    search_value: str = Field(..., min_length=1, max_length=120)


class GetPatientProfileInput(BaseModel):
    """Validated input schema for get_patient_profile tool."""

    clinic_id: str = Field(..., min_length=1, max_length=64)
    patient_id: str = Field(..., min_length=1, max_length=64)


class UpdatePatientInput(BaseModel):
    """Validated input schema for update_patient tool."""

    clinic_id: str = Field(..., min_length=1, max_length=64)
    patient_id: str = Field(..., min_length=1, max_length=64)
    patient_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone_number: str | None = Field(default=None, min_length=7, max_length=24)
    email: str | None = Field(default=None, max_length=160)
    date_of_birth: date | None = None
    gender: PatientGender | None = None


class GetPatientAppointmentsInput(BaseModel):
    """Validated input schema for get_patient_appointments tool."""

    clinic_id: str = Field(..., min_length=1, max_length=64)
    patient_id: str = Field(..., min_length=1, max_length=64)
    category: Literal["upcoming", "history", "all"] = "upcoming"


@dataclass(frozen=True, slots=True)
class RegisteredTool:
    """Allowlisted tool entry with Pydantic input schema and async handler."""

    name: str
    description: str
    input_model: type[BaseModel]
    parameters_schema: dict[str, Any]
    handler: Callable[[BaseModel], Awaitable[dict[str, Any]]]


class ToolRegistry:
    """Explicit allowlist registry separating LLM tool requests from execution."""

    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(self, tool: RegisteredTool) -> None:
        """Register an explicitly allowlisted tool."""
        self._tools[tool.name] = tool

    def list_definitions(self) -> list[LLMToolDefinition]:
        """Return LLM-facing declarative tool definitions."""
        return [
            LLMToolDefinition(
                name=t.name,
                description=t.description,
                parameters_schema=t.parameters_schema,
            )
            for t in self._tools.values()
        ]

    def is_allowed(self, tool_name: str) -> bool:
        """Check whether a tool name is in the explicit allowlist."""
        return tool_name in self._tools

    async def execute(self, tool_name: str, raw_arguments: dict[str, Any]) -> dict[str, Any]:
        """Validate tool name against allowlist and arguments against Pydantic schema."""
        tool = self._tools.get(tool_name)
        if tool is None:
            raise ToolExecutionError(f"Tool '{tool_name}' is not allowlisted for execution.")

        if not isinstance(raw_arguments, dict):
            raise ToolExecutionError(f"Tool '{tool_name}' arguments must be a JSON object.")

        try:
            validated = tool.input_model.model_validate(raw_arguments)
        except ValidationError as exc:
            raise ToolExecutionError(f"Invalid arguments for tool '{tool_name}'.") from exc

        return await tool.handler(validated)


async def _handle_capabilities(args: BaseModel) -> dict[str, Any]:
    assert isinstance(args, CapabilitiesInput)
    return {
        "topic": args.topic,
        "supported_languages": ["ta", "ta-en", "en"],
        "administrative_only": True,
        "booking_enabled": False,
    }


def create_default_tool_registry() -> ToolRegistry:
    """Create the Phase 3 safe tool registry containing only harmless read-only tools."""
    registry = ToolRegistry()
    registry.register(
        RegisteredTool(
            name="check_receptionist_capabilities",
            description="Check the AI receptionist's supported languages and administrative scope.",
            input_model=CapabilitiesInput,
            parameters_schema={
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": "Topic to check (e.g. general, languages).",
                    }
                },
            },
            handler=_handle_capabilities,
        )
    )
    return registry


def create_appointment_tool_registry(
    *,
    scoped_clinic_id: str,
    knowledge_service: ClinicKnowledgeService,
    availability_service: AvailabilityService,
    booking_service: BookingService,
    patient_service: PatientService | None = None,
    identity_verified: bool = False,
) -> ToolRegistry:
    """Create a tenant-locked tool registry for clinic, appointment, and patient operations."""
    registry = create_default_tool_registry()

    def _enforce_tenant(requested_clinic_id: str) -> None:
        if requested_clinic_id != scoped_clinic_id:
            raise ToolExecutionError(
                f"Tenant isolation violation: cannot access clinic '{requested_clinic_id}'."
            )

    async def _handle_check_doctors(args: BaseModel) -> dict[str, Any]:
        assert isinstance(args, CheckDoctorsInput)
        _enforce_tenant(args.clinic_id)
        doctors = knowledge_service.get_doctors(
            scoped_clinic_id,
            speciality=args.speciality,
            doctor_name=args.doctor_name,
        )
        return {
            "clinic_id": scoped_clinic_id,
            "doctors": [
                {
                    "doctor_id": d.doctor_id,
                    "name": d.name,
                    "speciality": d.speciality,
                    "consultation_fee": d.consultation_fee,
                    "languages_spoken": d.languages_spoken,
                }
                for d in doctors
            ],
        }

    async def _handle_check_availability(args: BaseModel) -> dict[str, Any]:
        assert isinstance(args, CheckAvailabilityInput)
        _enforce_tenant(args.clinic_id)
        try:
            avail = availability_service.get_doctor_availability(
                scoped_clinic_id, args.doctor_id, args.requested_date
            )
            return {
                "clinic_id": avail.clinic_id,
                "doctor_id": avail.doctor_id,
                "doctor_name": avail.doctor_name,
                "date": avail.date.isoformat(),
                "timezone": avail.timezone,
                "schedule_configured": avail.schedule_configured,
                "available_slots": [s.model_dump() for s in avail.available_slots],
                "message": avail.message,
            }
        except AppError as exc:
            return {"error": exc.message, "available_slots": []}

    async def _handle_book_appointment(args: BaseModel) -> dict[str, Any]:
        assert isinstance(args, BookAppointmentInput)
        _enforce_tenant(args.clinic_id)
        try:
            req = AppointmentCreateRequest(
                doctor_id=args.doctor_id,
                patient_id=args.patient_id,
                patient_name=args.patient_name,
                patient_phone=args.patient_phone,
                appointment_date=args.appointment_date,
                start_time=args.start_time,
                reason_for_visit=args.reason_for_visit,
            )
            record = booking_service.book_appointment(scoped_clinic_id, req)
            return {
                "booking_status": "CONFIRMED",
                "appointment_id": record.appointment_id,
                "clinic_id": record.clinic_id,
                "doctor_id": record.doctor_id,
                "appointment_date": record.appointment_date.isoformat(),
                "start_time": record.start_time,
                "end_time": record.end_time,
            }
        except (AppError, ValidationError) as exc:
            msg = exc.message if isinstance(exc, AppError) else "Invalid booking details."
            return {"booking_status": "FAILED", "error": msg}

    registry.register(
        RegisteredTool(
            name="check_doctors",
            description="List doctors belonging to this clinic, optionally filtered by speciality or name.",
            input_model=CheckDoctorsInput,
            parameters_schema={
                "type": "object",
                "properties": {
                    "clinic_id": {"type": "string"},
                    "speciality": {"type": "string"},
                    "doctor_name": {"type": "string"},
                },
                "required": ["clinic_id"],
            },
            handler=_handle_check_doctors,
        )
    )
    registry.register(
        RegisteredTool(
            name="check_availability",
            description="Check actual available appointment slots for a doctor on a YYYY-MM-DD date.",
            input_model=CheckAvailabilityInput,
            parameters_schema={
                "type": "object",
                "properties": {
                    "clinic_id": {"type": "string"},
                    "doctor_id": {"type": "string"},
                    "requested_date": {"type": "string", "description": "YYYY-MM-DD"},
                },
                "required": ["clinic_id", "doctor_id", "requested_date"],
            },
            handler=_handle_check_availability,
        )
    )
    registry.register(
        RegisteredTool(
            name="book_appointment",
            description="Book a confirmed appointment ONLY after the patient explicitly confirms all details.",
            input_model=BookAppointmentInput,
            parameters_schema={
                "type": "object",
                "properties": {
                    "clinic_id": {"type": "string"},
                    "doctor_id": {"type": "string"},
                    "patient_id": {"type": "string"},
                    "patient_name": {"type": "string"},
                    "patient_phone": {"type": "string"},
                    "appointment_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "start_time": {"type": "string", "description": "HH:MM (24-hour)"},
                    "reason_for_visit": {"type": "string"},
                },
                "required": [
                    "clinic_id",
                    "doctor_id",
                    "patient_name",
                    "patient_phone",
                    "appointment_date",
                    "start_time",
                ],
            },
            handler=_handle_book_appointment,
        )
    )

    if patient_service is not None:
        async def _handle_register_patient(args: BaseModel) -> dict[str, Any]:
            assert isinstance(args, RegisterPatientInput)
            _enforce_tenant(args.clinic_id)
            try:
                req = PatientCreateRequest(
                    patient_name=args.patient_name,
                    phone_number=args.phone_number,
                    email=args.email,
                    date_of_birth=args.date_of_birth,
                    gender=args.gender,
                )
                res = patient_service.register_patient(scoped_clinic_id, req)
                return {
                    "status": res.status,
                    "patient_id": res.patient.patient_id,
                    "patient_name": res.patient.patient_name,
                    "masked_phone": res.patient.masked_phone,
                }
            except (AppError, ValidationError) as exc:
                msg = exc.message if isinstance(exc, AppError) else "Invalid patient details."
                return {"status": "FAILED", "error": msg}

        async def _handle_search_patient(args: BaseModel) -> dict[str, Any]:
            assert isinstance(args, SearchPatientInput)
            _enforce_tenant(args.clinic_id)
            try:
                kwargs: dict[str, str] = {args.search_type: args.search_value}
                matches = patient_service.search_patients(scoped_clinic_id, **kwargs)
                return {
                    "clinic_id": scoped_clinic_id,
                    "count": len(matches),
                    "matches": [m.model_dump() for m in matches],
                }
            except AppError as exc:
                return {"error": exc.message, "matches": []}

        async def _handle_get_patient_profile(args: BaseModel) -> dict[str, Any]:
            assert isinstance(args, GetPatientProfileInput)
            _enforce_tenant(args.clinic_id)
            try:
                rec = patient_service.get_patient_profile(
                    scoped_clinic_id, args.patient_id, verified=identity_verified
                )
                return rec.model_dump(mode="json")
            except AppError as exc:
                return {"error": exc.message}

        async def _handle_update_patient(args: BaseModel) -> dict[str, Any]:
            assert isinstance(args, UpdatePatientInput)
            _enforce_tenant(args.clinic_id)
            try:
                req = PatientUpdateRequest(
                    patient_name=args.patient_name,
                    phone_number=args.phone_number,
                    email=args.email,
                    date_of_birth=args.date_of_birth,
                    gender=args.gender,
                )
                rec = patient_service.update_patient_profile(
                    scoped_clinic_id, args.patient_id, req, verified=identity_verified
                )
                return {"status": "UPDATED", "patient_id": rec.patient_id}
            except (AppError, ValidationError) as exc:
                msg = exc.message if isinstance(exc, AppError) else "Invalid update details."
                return {"status": "FAILED", "error": msg}

        async def _handle_get_patient_appointments(args: BaseModel) -> dict[str, Any]:
            assert isinstance(args, GetPatientAppointmentsInput)
            _enforce_tenant(args.clinic_id)
            try:
                res = patient_service.get_patient_appointments(
                    scoped_clinic_id,
                    args.patient_id,
                    category=args.category,
                    verified=identity_verified,
                )
                return res.model_dump(mode="json")
            except AppError as exc:
                return {"error": exc.message, "appointments": []}

        registry.register(
            RegisteredTool(
                name="register_patient",
                description="Register a new patient in this clinic or check if a matching profile exists.",
                input_model=RegisterPatientInput,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "clinic_id": {"type": "string"},
                        "patient_name": {"type": "string"},
                        "phone_number": {"type": "string"},
                        "email": {"type": "string"},
                        "date_of_birth": {"type": "string"},
                        "gender": {"type": "string"},
                    },
                    "required": ["clinic_id", "patient_name", "phone_number"],
                },
                handler=_handle_register_patient,
            )
        )
        registry.register(
            RegisteredTool(
                name="search_patient",
                description="Search patients in this clinic by patient_id, phone_number, or patient_name.",
                input_model=SearchPatientInput,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "clinic_id": {"type": "string"},
                        "search_type": {
                            "type": "string",
                            "enum": ["patient_id", "phone_number", "patient_name"],
                        },
                        "search_value": {"type": "string"},
                    },
                    "required": ["clinic_id", "search_type", "search_value"],
                },
                handler=_handle_search_patient,
            )
        )
        registry.register(
            RegisteredTool(
                name="get_patient_profile",
                description="Retrieve verified patient profile details.",
                input_model=GetPatientProfileInput,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "clinic_id": {"type": "string"},
                        "patient_id": {"type": "string"},
                    },
                    "required": ["clinic_id", "patient_id"],
                },
                handler=_handle_get_patient_profile,
            )
        )
        registry.register(
            RegisteredTool(
                name="update_patient",
                description="Update permitted fields on a verified patient profile.",
                input_model=UpdatePatientInput,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "clinic_id": {"type": "string"},
                        "patient_id": {"type": "string"},
                        "patient_name": {"type": "string"},
                        "phone_number": {"type": "string"},
                        "email": {"type": "string"},
                    },
                    "required": ["clinic_id", "patient_id"],
                },
                handler=_handle_update_patient,
            )
        )
        registry.register(
            RegisteredTool(
                name="get_patient_appointments",
                description="Retrieve upcoming or historical appointments for a verified patient.",
                input_model=GetPatientAppointmentsInput,
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "clinic_id": {"type": "string"},
                        "patient_id": {"type": "string"},
                        "category": {"type": "string", "enum": ["upcoming", "history", "all"]},
                    },
                    "required": ["clinic_id", "patient_id"],
                },
                handler=_handle_get_patient_appointments,
            )
        )

    return registry
