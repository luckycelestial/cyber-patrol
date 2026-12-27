from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class IndicatorType(str, Enum):
    URL = "url"
    DOMAIN = "domain"
    UPI_ID = "upi_id"
    PAYMENT_ID = "payment_id"
    PHONE = "phone"
    EMAIL = "email"
    SOCIAL_HANDLE = "social_handle"
    TELEGRAM = "telegram"
    WHATSAPP = "whatsapp"
    CRYPTO = "crypto"
    OTHER = "other"


class ExtractionMethod(str, Enum):
    REGEX = "regex"
    NLP = "nlp"
    LLM = "llm"
    OCR = "ocr"
    STRUCTURED_FIELD = "structured_field"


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
    raw_value: Optional[str] = None
    source_span: Optional[str] = None
    span_start: Optional[int] = None
    span_end: Optional[int] = None
    method: ExtractionMethod = ExtractionMethod.REGEX
    field_name: Optional[str] = None
    reasons: List[str] = Field(default_factory=list)
    is_recommendation: bool = True
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ExtractionResult(BaseModel):
    indicators: List[Indicator] = Field(default_factory=list)
    normalised_text: str = ""
    llm_used: bool = False
    llm_model: Optional[str] = None
    degraded: bool = False
    degradation_reason: Optional[str] = None
    rejected_llm_candidates: List[Dict[str, Any]] = Field(default_factory=list)
    ocr_used: bool = False
    ocr_engine: Optional[str] = None
    warnings: List[str] = Field(default_factory=list)
    is_recommendation: bool = True


class Complaint(BaseModel):
    id: str
    source: str = "manual"
    narrative: str = ""
    reported_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    amount_inr: Optional[float] = None
    suspect_fields: Dict[str, Any] = Field(default_factory=dict)
    indicators: List[Indicator] = Field(default_factory=list)


class TaxonomyAnswer(BaseModel):
    question_id: str
    question: str
    answer: Optional[bool] = None
    evidence: List[str] = Field(default_factory=list)
    reason: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class RedFlagReason(BaseModel):
    flag: str
    triggered: bool = True
    reason: str = ""
    evidence: List[str] = Field(default_factory=list)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class ClassificationResult(BaseModel):
    website_type: str = "undetermined"
    fraud_type: str = "Suspicious - category undetermined"
    claimed_brand: Optional[str] = None
    brand_domain_match: Optional[bool] = None
    brand_domain_reason: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reasoning: str = ""
    key_indicators: List[str] = Field(default_factory=list)
    supporting_evidence: List[str] = Field(default_factory=list)
    taxonomy_answers: List[TaxonomyAnswer] = Field(default_factory=list)
    red_flags: List[RedFlagReason] = Field(default_factory=list)
    flag_keys: List[str] = Field(default_factory=list)
    fallback_triggered: bool = False
    fallback_reason: Optional[str] = None
    llm_used: bool = False
    llm_model: Optional[str] = None
    degraded: bool = False
    degradation_reason: Optional[str] = None
    few_shot_example_ids: List[str] = Field(default_factory=list)
    is_recommendation: bool = True


class QRResult(BaseModel):
    decoded: bool = False
    is_upi: bool = False
    raw_payload: str = ""
    pa: Optional[str] = None
    pn: Optional[str] = None
    am: Optional[str] = None
    amount_inr: Optional[float] = None
    decode_method: Optional[str] = None
    attempts: List[str] = Field(default_factory=list)
    claimed_brand: Optional[str] = None
    normalised_payee: Optional[str] = None
    normalised_brand: Optional[str] = None
    fuzzy_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    mismatch: Optional[bool] = None
    verdict: str = "not_applicable"
    red_flag: bool = False
    llm_used: bool = False
    llm_model: Optional[str] = None
    degraded: bool = False
    degradation_reason: Optional[str] = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reasons: List[str] = Field(default_factory=list)
    is_recommendation: bool = True


class CaptureSnapshot(BaseModel):
    url: str
    final_url: Optional[str] = None
    redirect_chain: List[str] = Field(default_factory=list)
    user_agent: str = "desktop"
    status_code: Optional[int] = None
    html: str = ""
    visible_text: str = ""
    forms: List[Dict[str, Any]] = Field(default_factory=list)
    payment_elements: List[str] = Field(default_factory=list)
    screenshot_path: Optional[str] = None
    headers: Dict[str, str] = Field(default_factory=dict)


class CloakingFeatures(BaseModel):
    text_similarity: float = Field(default=1.0, ge=0.0, le=1.0)
    form_diff_score: float = Field(default=0.0, ge=0.0, le=1.0)
    payment_diff_score: float = Field(default=0.0, ge=0.0, le=1.0)
    final_url_differs: bool = False
    final_domain_differs: bool = False
    redirect_chain_diff_score: float = Field(default=0.0, ge=0.0, le=1.0)
    screenshot_phash_distance: Optional[int] = None
    screenshot_similarity: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    desktop_form_count: int = 0
    mobile_form_count: int = 0
    desktop_payment_count: int = 0
    mobile_payment_count: int = 0
    details: Dict[str, Any] = Field(default_factory=dict)


class CloakingResult(BaseModel):
    cloaking_detected: bool = False
    score: float = Field(default=0.0, ge=0.0, le=1.0)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    features: CloakingFeatures = Field(default_factory=CloakingFeatures)
    triggered_rules: List[str] = Field(default_factory=list)
    reasons: List[str] = Field(default_factory=list)
    thresholds_used: Dict[str, float] = Field(default_factory=dict)
    degraded: bool = False
    warnings: List[str] = Field(default_factory=list)
    is_recommendation: bool = True


class FeedbackExample(BaseModel):
    example_id: str
    target_id: str
    decision: VerificationStatus
    label_text: str = ""
    narrative: str = ""
    claimed_brand: Optional[str] = None
    favicon_hash: Optional[str] = None
    upi_ids: List[str] = Field(default_factory=list)
    domains: List[str] = Field(default_factory=list)
    fraud_type: Optional[str] = None
    indicators: List[Indicator] = Field(default_factory=list)
    taxonomy_answers: List[TaxonomyAnswer] = Field(default_factory=list)
    analyst_notes: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: Dict[str, Any] = Field(default_factory=dict)


class RiskProfile(BaseModel):
    target_id: str
    overall_risk: float = Field(ge=0.0, le=100.0)
    payment_risk: float = Field(ge=0.0, le=100.0)
    fraud_type: str = "Suspicious - category undetermined"
    website_type: Optional[str] = None
    claimed_brand: Optional[str] = None
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    explanation: str = ""
    red_flags: List[str] = Field(default_factory=list)
    red_flag_reasons: List[RedFlagReason] = Field(default_factory=list)
    status: VerificationStatus = VerificationStatus.PENDING
    is_recommendation: bool = True


class Notice(BaseModel):
    notice_id: str
    target_id: str
    section: str = "Section 79(3)(b) IT Act, 2000"
    recipient: str
    evidence_hash: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    file_path: Optional[str] = None
