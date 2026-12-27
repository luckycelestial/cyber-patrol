from fastapi import APIRouter

from backend.core.browsers.common import is_offline_replay
from backend.core.scorer import load_scoring_config

router = APIRouter()


@router.get("/scoring")
def get_scoring_config():
    return load_scoring_config()


@router.get("/status")
def get_system_status():
    """Return non-secret runtime capability status for the investigator console."""
    return {
        "api_version": "0.1.0",
        "offline_replay_mode": is_offline_replay(),
        "orchestration_mode": "langgraph_state_graph",
        "classifier_mode": "keyword_rule_based",
        "llm_integration_active": False,
        "langgraph_active": True,
        "qr_decoder_active": False,
        "domain_enrichment_active": True,
        "notice_output_format": "plain_text_draft",
        "auto_dispatch_enabled": False,
    }
