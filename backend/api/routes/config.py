from fastapi import APIRouter
from backend.core.scorer import load_scoring_config

router = APIRouter()


@router.get("/scoring")
def get_scoring_config():
    return load_scoring_config()
