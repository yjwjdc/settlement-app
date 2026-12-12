from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.actors import ActorType
from app.db import get_session
from app.models import Dealer, Manager
from app.schemas import ActorResponse

router = APIRouter()


@router.get("/actors", response_model=list[ActorResponse])
def list_actors(session: Annotated[Session, Depends(get_session)]) -> list[ActorResponse]:
    """Selectable actors: managers, then dealers, each by id. Requires no actor headers."""
    managers = session.execute(select(Manager.id, Manager.name).order_by(Manager.id))
    dealers = session.execute(select(Dealer.id, Dealer.name).order_by(Dealer.id))
    return [
        ActorResponse(type=ActorType.MANAGER, id=actor_id, name=name) for actor_id, name in managers
    ] + [ActorResponse(type=ActorType.DEALER, id=actor_id, name=name) for actor_id, name in dealers]
