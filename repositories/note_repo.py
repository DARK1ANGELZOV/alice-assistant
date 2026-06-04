from datetime import datetime, time, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import delete, select, and_
from models.note import RawNote

class NoteRepository:
    def __init__(self, db_session: AsyncSession):
        self.db = db_session

    async def add_note(self, user_id: str, text: str) -> RawNote:
        note = RawNote(user_id=user_id, text=text)
        self.db.add(note)
        return note

    async def get_notes_for_today(self, user_id: str) -> list[RawNote]:
        now = datetime.now(timezone.utc)
        today_start = datetime.combine(now.date(), time.min, tzinfo=timezone.utc)
        today_end = datetime.combine(now.date(), time.max, tzinfo=timezone.utc)

        query = select(RawNote).where(
            and_(
                RawNote.user_id == user_id,
                RawNote.created_at >= today_start,
                RawNote.created_at <= today_end
            )
        ).order_by(RawNote.created_at.asc(), RawNote.id.asc())
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def delete_all(self, user_id: str) -> int:
        result = await self.db.execute(
            delete(RawNote).where(RawNote.user_id == user_id)
        )
        return result.rowcount or 0
