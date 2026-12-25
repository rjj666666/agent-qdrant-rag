from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from middleware.auth_middleware import get_current_user, get_db
from db.crud import get_user_kbs, get_user_teams

router = APIRouter(prefix="/api/user", tags=["用户资源"])

@router.get("/accessible-resources")
def get_resources(
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    uid = current_user.user_id
    kbs = get_user_kbs(db, uid)
    teams = get_user_teams(db, uid)

    return {
        "kbs": [{"kb_id": item.kb_id, "name": item.name} for item in kbs],
        "teams": [{"team_id": item.team_id, "name": item.name} for item in teams]
    }
