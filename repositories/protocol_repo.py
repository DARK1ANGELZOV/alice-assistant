from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.protocol import ProtocolSnapshot


class ProtocolRepository:
    def __init__(self, db_session: AsyncSession):
        self.db = db_session

    async def add_protocol(self, user_id: str, content_json: str) -> ProtocolSnapshot:
        protocol = ProtocolSnapshot(user_id=user_id, content_json=content_json)
        self.db.add(protocol)
        await self.db.flush()
        return protocol

    async def get_latest(self, user_id: str) -> ProtocolSnapshot | None:
        query = (
            select(ProtocolSnapshot)
            .where(ProtocolSnapshot.user_id == user_id)
            .order_by(ProtocolSnapshot.created_at.desc(), ProtocolSnapshot.id.desc())
            .limit(1)
        )
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def delete_all(self, user_id: str) -> int:
        result = await self.db.execute(
            delete(ProtocolSnapshot).where(ProtocolSnapshot.user_id == user_id)
        )
        return result.rowcount or 0
