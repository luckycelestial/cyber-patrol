from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class IndicatorType(str, Enum):
    URL = "url"
    DOMAIN = "domain"
    UPI_ID = "upi_id"
    PHONE = "phone"
    EMAIL = "email"
    CRYPTO = "crypto"


class VerificationStatus(str, Enum):
    PENDING = "pending"
    VERIFIED_FRAUD = "verified_fraud"
    FALSE_POSITIVE = "false_positive"
    NEEDS_REVIEW = "needs_review"


class Indicator(BaseModel):
    type: IndicatorType
    value: str
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    source: str = "extractor"
    metadata: Dict[str, Any] = Field(default_factory=dict)


class Complaint(BaseModel):
    id: str
    source: str = "manual"
    narrative: str = ""
    reported_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    amount_inr: Optional[float] = None
    indicators: List[Indicator] = Field(default_factory=list)


class RiskProfile(BaseModel):
    target_id: str
    overall_risk: float = Field(ge=0.0, le=100.0)
    payment_risk: float = Field(ge=0.0, le=100.0)
    fraud_type: str = "unknown"
    explanation: str = ""
    red_flags: List[str] = Field(default_factory=list)
    status: VerificationStatus = VerificationStatus.PENDING


class Notice(BaseModel):
    notice_id: str
    target_id: str
    section: str = "Section 79(3)(b) IT Act, 2000"
    recipient: str
    evidence_hash: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    file_path: Optional[str] = None
