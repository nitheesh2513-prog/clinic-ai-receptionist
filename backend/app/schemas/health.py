"""Pydantic schemas for health-check endpoints."""

from datetime import datetime

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response schema for service health status."""

    status: str
    service: str
    version: str
    environment: str
    timezone: str
    timestamp: datetime


class ReadinessResponse(BaseModel):
    """Response schema for dependency readiness check."""

    status: str
    database: str
    environment: str
    timestamp: datetime
