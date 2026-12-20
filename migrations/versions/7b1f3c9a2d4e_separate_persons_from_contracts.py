"""separate persons from contracts (ADR-10)

Revision ID: 7b1f3c9a2d4e
Revises: 2c756a829851
Create Date: 2026-11-13 20:45:00.000000

"""
from datetime import datetime, timezone
from typing import Sequence, Union

import sqlalchemy as sa
import uuid6
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7b1f3c9a2d4e"
down_revision: Union[str, Sequence[str], None] = "2c756a829851"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. tabela de pessoas
    op.create_table(
        "persons",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("public_id", sa.String(length=36), nullable=False),
        sa.Column("cpf", sa.String(length=11), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("cpf ~ '^[0-9]{11}$'", name="ck_persons_cpf_digits"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("cpf"),
        sa.UniqueConstraint("public_id"),
    )

    # 2. novas colunas em workers, ainda NULL para receber os dados
    op.add_column("workers", sa.Column("person_id", sa.BigInteger(), nullable=True))
    op.add_column("workers", sa.Column("admission_date", sa.Date(), nullable=True))
    op.add_column("workers", sa.Column("termination_date", sa.Date(), nullable=True))

    # 3. migração de dados: uma pessoa por CPF existente
    #    public_id gerado em Python: PostgreSQL 16 não tem uuidv7() (ADR-03)
    bind = op.get_bind()
    rows = bind.execute(
        sa.text("SELECT DISTINCT ON (cpf) cpf, name FROM workers ORDER BY cpf, id")
    ).all()
    if rows:
        now = datetime.now(timezone.utc)
        persons = sa.table(
            "persons",
            sa.column("public_id", sa.String),
            sa.column("cpf", sa.String),
            sa.column("name", sa.String),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("updated_at", sa.DateTime(timezone=True)),
        )
        op.bulk_insert(
            persons,
            [
                {
                    "public_id": str(uuid6.uuid7()),
                    "cpf": row.cpf,
                    "name": row.name,
                    "created_at": now,
                    "updated_at": now,
                }
                for row in rows
            ],
        )

    op.execute(
        "UPDATE workers w SET person_id = p.id FROM persons p WHERE p.cpf = w.cpf"
    )
    op.execute(
        "UPDATE workers w "
        "SET admission_date = c.admission_date, termination_date = c.termination_date "
        "FROM clt_contracts c WHERE c.id = w.id"
    )

    # 4. agora os dados existem: aplicar NOT NULL e regras
    op.alter_column("workers", "person_id", nullable=False)
    op.alter_column("workers", "admission_date", nullable=False)
    op.create_foreign_key(
        "workers_person_id_fkey", "workers", "persons", ["person_id"], ["id"]
    )
    op.create_check_constraint(
        "ck_workers_valid_period",
        "workers",
        "termination_date IS NULL OR termination_date >= admission_date",
    )
    # op.create_exclude_constraint() do Alembic falha com expressões sa.text(...)
    # ao montar a tabela temporária (tenta criar Column com name=None).
    op.execute(
        "ALTER TABLE workers "
        "ADD CONSTRAINT ex_workers_no_overlap_per_employer "
        "EXCLUDE USING gist ("
        "person_id WITH =, "
        "employer_id WITH =, "
        "daterange(admission_date, termination_date, '[]') WITH &&"
        ")"
    )

    # 5. remover o que mudou de lugar
    op.drop_constraint("workers_cpf_key", "workers", type_="unique")
    op.drop_column("workers", "cpf")
    op.drop_column("workers", "name")
    op.drop_column("clt_contracts", "admission_date")
    op.drop_column("clt_contracts", "termination_date")


def downgrade() -> None:
    # falha de propósito se já houver readmissões (mesmo CPF em 2 vínculos):
    # o esquema antigo não consegue representá-las (ADR-10, Limitações)
    op.add_column("clt_contracts", sa.Column("admission_date", sa.Date(), nullable=True))
    op.add_column("clt_contracts", sa.Column("termination_date", sa.Date(), nullable=True))
    op.execute(
        "UPDATE clt_contracts c "
        "SET admission_date = w.admission_date, termination_date = w.termination_date "
        "FROM workers w WHERE w.id = c.id"
    )
    op.alter_column("clt_contracts", "admission_date", nullable=False)

    op.add_column("workers", sa.Column("name", sa.String(length=255), nullable=True))
    op.add_column("workers", sa.Column("cpf", sa.String(length=11), nullable=True))
    op.execute(
        "UPDATE workers w SET cpf = p.cpf, name = p.name "
        "FROM persons p WHERE p.id = w.person_id"
    )
    op.alter_column("workers", "name", nullable=False)
    op.alter_column("workers", "cpf", nullable=False)
    op.create_unique_constraint("workers_cpf_key", "workers", ["cpf"])

    op.drop_constraint("ex_workers_no_overlap_per_employer", "workers")
    op.drop_constraint("ck_workers_valid_period", "workers", type_="check")
    op.drop_constraint("workers_person_id_fkey", "workers", type_="foreignkey")
    op.drop_column("workers", "termination_date")
    op.drop_column("workers", "admission_date")
    op.drop_column("workers", "person_id")

    op.drop_table("persons")
