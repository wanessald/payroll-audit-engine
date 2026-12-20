from datetime import date, datetime, timezone

import uuid6
from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, String, text
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Worker(Base):
    """Vínculo de trabalho (ADR-04). A pessoa fica em persons (ADR-10)."""

    __tablename__ = "workers"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    public_id: Mapped[str] = mapped_column(
        String(36),
        unique=True,
        nullable=False,
        default=lambda: str(uuid6.uuid7()),
    )

    contract_type: Mapped[str] = mapped_column(String(20), nullable=False)

    # quem é a pessoa deste vínculo (ADR-10)
    person_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("persons.id"),
        nullable=False,
    )

    employer_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("employers.id"),
        nullable=False,
    )

    # período do vínculo, comum a todos os tipos (ADR-10)
    admission_date: Mapped[date] = mapped_column(Date, nullable=False)
    # NULL = vínculo ativo | preenchido = último dia do vínculo
    termination_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        CheckConstraint(
            "termination_date IS NULL OR termination_date >= admission_date",
            name="ck_workers_valid_period",
        ),
        # mesma pessoa + mesmo empregador + períodos sobrepostos = recusado (ADR-10)
        # '[]': o dia da rescisão pertence ao vínculo antigo
        ExcludeConstraint(
            ("person_id", "="),
            ("employer_id", "="),
            (text("daterange(admission_date, termination_date, '[]')"), "&&"),
            using="gist",
            name="ex_workers_no_overlap_per_employer",
        ),
    )

    __mapper_args__ = {
        "polymorphic_on": contract_type,
        "polymorphic_identity": "worker",
    }
