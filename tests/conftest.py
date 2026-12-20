import os
from pathlib import Path

import pytest

# DEVE vir antes de qualquer import de app.*: o settings é lido uma única
# vez, no import. Variável de ambiente tem prioridade sobre o .env.
os.environ["POSTGRES_DB"] = "payroll_audit_test"

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.database import engine  # noqa: E402

RAIZ_DO_PROJETO = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def garantir_banco_de_teste():
    """Trava de segurança: nenhum teste roda fora de um banco de teste."""
    nome_do_banco = engine.url.database
    if not nome_do_banco.endswith("_test"):
        pytest.exit(
            f"Abortando: os testes apontam para '{nome_do_banco}', "
            "que não é um banco de teste.",
            returncode=1,
        )


@pytest.fixture(scope="session", autouse=True)
def migrar_banco_de_teste(garantir_banco_de_teste):
    """Leva o banco de teste até a última migration antes da sessão (ADR-09).

    Depende da trava acima: só migra depois de confirmar o sufixo "_test".
    Se o banco já estiver em head, o upgrade não faz nada.
    Config() sem alembic.ini: evita que o fileConfig do env.py
    reconfigure (e silencie) os loggers do Pytest.
    """
    config = Config()
    config.set_main_option("script_location", str(RAIZ_DO_PROJETO / "migrations"))
    command.upgrade(config, "head")


@pytest.fixture
def db_session():
    """Sessão isolada: tudo que o teste grava é desfeito no fim (ADR-09).

    A transação externa nunca é confirmada. Commits e begin_nested() dentro
    do teste viram SAVEPOINTs, então um erro esperado (IntegrityError) não
    contamina o restante do teste.
    """
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
