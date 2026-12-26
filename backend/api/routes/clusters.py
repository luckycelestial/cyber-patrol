from fastapi import APIRouter
from backend.core.clustering import build_infrastructure_clusters

router = APIRouter()


@router.get("/")
def get_clusters():
    return build_infrastructure_clusters([])
