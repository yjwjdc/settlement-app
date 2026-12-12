"""Current actor identification (spec 4.1) — the single place to swap for real authentication.

SECURITY LIMITATION (spec 4.1, 11): the actor is taken from the ``X-Actor-Type`` and
``X-Actor-Id`` request headers, which any client can forge. This is NOT a security
boundary; real authentication must replace ``get_current_actor`` before any production
deployment. Authorization rules (what an actor may see) are still enforced on the server
against the actor returned here, so only this dependency needs to change.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import UnauthenticatedError
from app.models import Dealer, Manager

# Plain ASCII digits without sign, spaces or leading zeros; at most 18 digits so the value
# always fits a 64-bit SQLite integer (a larger value would fail inside the driver).
_ACTOR_ID_PATTERN = re.compile(r"[1-9][0-9]{0,17}")


class ActorType(StrEnum):
    MANAGER = "MANAGER"
    DEALER = "DEALER"


@dataclass(frozen=True, slots=True)
class Actor:
    type: ActorType
    id: int
    name: str

    @property
    def is_manager(self) -> bool:
        return self.type is ActorType.MANAGER


def _parse_headers(actor_type: str | None, actor_id: str | None) -> tuple[ActorType, int]:
    if actor_type is None or actor_id is None:
        raise UnauthenticatedError
    try:
        parsed_type = ActorType(actor_type)
    except ValueError:
        raise UnauthenticatedError from None
    if not _ACTOR_ID_PATTERN.fullmatch(actor_id):
        raise UnauthenticatedError
    return parsed_type, int(actor_id)


def get_current_actor(
    session: Annotated[Session, Depends(get_session)],
    x_actor_type: Annotated[str | None, Header()] = None,
    x_actor_id: Annotated[str | None, Header()] = None,
) -> Actor:
    """Resolve the requesting actor or raise 401 ``UNAUTHENTICATED``.

    Missing or malformed headers and actors that do not exist are all rejected the same
    way, so the response does not reveal which ids exist.
    """
    actor_type, actor_id = _parse_headers(x_actor_type, x_actor_id)
    model = Manager if actor_type is ActorType.MANAGER else Dealer
    name = session.scalar(select(model.name).where(model.id == actor_id))
    if name is None:
        raise UnauthenticatedError
    return Actor(type=actor_type, id=actor_id, name=name)


CurrentActor = Annotated[Actor, Depends(get_current_actor)]
