import uuid
from datetime import date, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.obligation import Category, Obligation, Payment, Recurrence, Status


class ObligationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, obligation: Obligation) -> Obligation:
        self.session.add(obligation)
        await self.session.flush()
        return obligation

    async def find_active_duplicate(self, title: str) -> Obligation | None:
        result = await self.session.execute(
            select(Obligation).where(
                func.lower(Obligation.title) == title.lower(),
                Obligation.status == Status.active,
            )
        )
        return result.scalar_one_or_none()

    async def get_by_id(self, obligation_id: uuid.UUID) -> Obligation | None:
        result = await self.session.execute(
            select(Obligation).where(Obligation.id == obligation_id)
        )
        return result.scalar_one_or_none()

    async def list_obligations(
        self,
        category: Category | None = None,
        status: Status | None = None,
    ) -> list[Obligation]:
        query = select(Obligation).order_by(Obligation.next_payment_date.asc())
        if category:
            query = query.where(Obligation.category == category)
        if status:
            query = query.where(Obligation.status == status)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def lazy_expiry(self, today: date) -> int:
        stmt = (
            update(Obligation)
            .where(
                Obligation.recurrence.is_(None),
                Obligation.status == Status.active,
                Obligation.next_payment_date < today,
            )
            .values(status=Status.expired)
            .execution_options(synchronize_session=False)
        )
        result = await self.session.execute(stmt)
        return result.rowcount

    async def get_upcoming(self, days: int = 7) -> list[Obligation]:
        today = date.today()
        end_date = today + timedelta(days=days)
        result = await self.session.execute(
            select(Obligation).where(
                Obligation.next_payment_date >= today,
                Obligation.next_payment_date <= end_date,
            )
        )
        return list(result.scalars().all())

    async def create_payment(self, payment: Payment) -> Payment:
        self.session.add(payment)
        await self.session.flush()
        return payment
