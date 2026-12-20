# Hipóteses do ADR-10: separação pessoa (persons) x vínculo (workers)
from datetime import date
from decimal import Decimal

import pytest
from psycopg2 import errors
from sqlalchemy.exc import IntegrityError

from app.domain.models import CLTContract, Employer, Person


# ---------- helpers ----------

def criar_empregador(session, cnpj: str) -> Employer:
    empregador = Employer(cnpj=cnpj, legal_name=f"Empresa {cnpj}")
    session.add(empregador)
    session.flush()
    return empregador


def criar_pessoa(session, cpf: str = "52998224725", nome: str = "Ana Souza") -> Person:
    pessoa = Person(cpf=cpf, name=nome)
    session.add(pessoa)
    session.flush()
    return pessoa


def novo_contrato(pessoa, empregador, admissao: date, rescisao: date | None = None) -> CLTContract:
    return CLTContract(
        person_id=pessoa.id,
        employer_id=empregador.id,
        position="Analista de Folha",
        base_salary=Decimal("3500.00"),
        admission_date=admissao,
        termination_date=rescisao,
    )


def gravar(session, obj):
    session.add(obj)
    session.flush()
    return obj


def esperar_violacao(session, obj, erro_esperado):
    """Tenta gravar dentro de um SAVEPOINT e confere o tipo do erro do PostgreSQL."""
    with pytest.raises(IntegrityError) as exc:
        with session.begin_nested():
            session.add(obj)
            session.flush()
    assert isinstance(exc.value.orig, erro_esperado), type(exc.value.orig)


# ---------- testes ----------

def test_readmissao_no_dia_seguinte_a_rescisao_e_aceita(db_session):
    empresa = criar_empregador(db_session, "11222333000181")
    ana = criar_pessoa(db_session)

    primeiro = gravar(db_session, novo_contrato(ana, empresa, date(2025, 1, 2), date(2025, 6, 30)))
    segundo = gravar(db_session, novo_contrato(ana, empresa, date(2025, 7, 1)))

    assert primeiro.id != segundo.id
    assert primeiro.person_id == segundo.person_id == ana.id


def test_readmissao_no_proprio_dia_da_rescisao_e_recusada(db_session):
    # fronteira '[]': o dia da rescisão ainda pertence ao vínculo antigo
    empresa = criar_empregador(db_session, "11222333000181")
    ana = criar_pessoa(db_session)
    gravar(db_session, novo_contrato(ana, empresa, date(2025, 1, 2), date(2025, 6, 30)))

    esperar_violacao(
        db_session,
        novo_contrato(ana, empresa, date(2025, 6, 30)),
        errors.ExclusionViolation,
    )


def test_novo_vinculo_com_outro_ativo_no_mesmo_empregador_e_recusado(db_session):
    # termination_date NULL = intervalo aberto, sobrepõe qualquer data futura
    empresa = criar_empregador(db_session, "11222333000181")
    ana = criar_pessoa(db_session)
    gravar(db_session, novo_contrato(ana, empresa, date(2025, 1, 2)))

    esperar_violacao(
        db_session,
        novo_contrato(ana, empresa, date(2026, 3, 1)),
        errors.ExclusionViolation,
    )


def test_vinculos_simultaneos_em_empregadores_diferentes_sao_aceitos(db_session):
    empresa_a = criar_empregador(db_session, "11222333000181")
    empresa_b = criar_empregador(db_session, "44555666000172")
    ana = criar_pessoa(db_session)

    gravar(db_session, novo_contrato(ana, empresa_a, date(2025, 1, 2)))
    gravar(db_session, novo_contrato(ana, empresa_b, date(2025, 3, 1)))

    assert db_session.query(CLTContract).filter_by(person_id=ana.id).count() == 2


def test_cpf_duplicado_em_persons_e_recusado(db_session):
    criar_pessoa(db_session, cpf="52998224725")

    esperar_violacao(
        db_session,
        Person(cpf="52998224725", name="Outra Pessoa"),
        errors.UniqueViolation,
    )


def test_cpf_fora_do_formato_e_recusado(db_session):
    esperar_violacao(
        db_session,
        Person(cpf="5299822472X", name="Formato Inválido"),
        errors.CheckViolation,
    )


def test_rescisao_antes_da_admissao_e_recusada(db_session):
    empresa = criar_empregador(db_session, "11222333000181")
    ana = criar_pessoa(db_session)

    esperar_violacao(
        db_session,
        novo_contrato(ana, empresa, date(2025, 6, 1), date(2025, 5, 31)),
        errors.CheckViolation,
    )
