import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.obligation import Category, Obligation, Payment, Recurrence, Status
from app.repositories.obligation import ObligationRepository
from app.schemas.obligation import (
    CurrencyTotal,
    ObligationCreate,
    ObligationRead,
    ObligationResponse,
    PaymentRead,
    UpcomingResponse,
)


class ObligationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = ObligationRepository(session)

    async def create_obligation(self, data: ObligationCreate) -> ObligationResponse:
        is_expired = data.next_payment_date < date.today()
        status = Status.expired if is_expired else Status.active

        duplicate = await self.repo.find_active_duplicate(data.title)
        warning = None
        if duplicate:
            warning = (
                f"Active obligation with title '{data.title}' already exists. "
                "Duplicate created."
            )

        obligation = Obligation(
            title=data.title,
            amount=data.amount,
            currency=data.currency,
            category=data.category,
            recurrence=data.recurrence,
            next_payment_date=data.next_payment_date,
            status=status,
        )
        created = await self.repo.create(obligation)
        await self.session.commit()

        return ObligationResponse(
            obligation=ObligationRead.model_validate(created),
            warning=warning,
        )

    async def list_obligations(
        self,
        category: Category | None = None,
        status: Status | None = None,
    ) -> list[ObligationRead]:
        await self.repo.lazy_expiry(date.today())
        await self.session.commit()

        obligations = await self.repo.list_obligations(category=category, status=status)
        return [ObligationRead.model_validate(o) for o in obligations]

    async def get_upcoming(self, days: int = 7) -> UpcomingResponse:
        obligations = await self.repo.get_upcoming(days)

        totals: dict[str, dict] = {}
        for o in obligations:
            if o.currency not in totals:
                totals[o.currency] = {"currency": o.currency, "total": Decimal("0"), "count": 0}
            totals[o.currency]["total"] += o.amount
            totals[o.currency]["count"] += 1

        currency_totals = [CurrencyTotal(**v) for v in totals.values()]

        renewal_alerts = [
            ObligationRead.model_validate(o)
            for o in obligations
            if o.category == Category.subscription and o.recurrence is not None
        ]

        obligation_reads = [ObligationRead.model_validate(o) for o in obligations]

        return UpcomingResponse(
            obligations=obligation_reads,
            totals=currency_totals,
            renewal_alerts=renewal_alerts,
        )

    async def pay(self, obligation_id: uuid.UUID) -> PaymentRead:
        obligation = await self.repo.get_by_id(obligation_id)
        if not obligation:
            raise ValueError(f"Obligation {obligation_id} not found")
        if obligation.status != Status.active:
            raise ValueError(f"Obligation is not active (status={obligation.status.value})")

        payment = Payment(
            obligation_id=obligation.id,
            amount=obligation.amount,
            currency=obligation.currency,
            paid_at=datetime.now(UTC),
        )
        created_payment = await self.repo.create_payment(payment)

        if obligation.recurrence is None:
            obligation.status = Status.cancelled
        else:
            obligation.next_payment_date = self._next_date(
                obligation.next_payment_date, obligation.recurrence
            )

        await self.session.commit()
        return PaymentRead.model_validate(created_payment)

    async def delete(self, obligation_id: uuid.UUID) -> None:
        obligation = await self.repo.get_by_id(obligation_id)
        if not obligation:
            raise ValueError(f"Obligation {obligation_id} not found")
        await self.session.delete(obligation)
        await self.session.commit()

    @staticmethod
    def _next_date(current: date, recurrence: Recurrence) -> date:
        if recurrence == Recurrence.monthly:
            return current + relativedelta(months=1)
        elif recurrence == Recurrence.quarterly:
            return current + relativedelta(months=3)
        elif recurrence == Recurrence.yearly:
            return current + relativedelta(years=1)
        raise ValueError(f"Unknown recurrence: {recurrence}")
