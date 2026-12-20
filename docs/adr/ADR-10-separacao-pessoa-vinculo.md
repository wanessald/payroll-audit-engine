ADR-10: Separar pessoa (persons) de vínculo (workers)

Resumo em linguagem simples:
Uma pessoa pode ter vários vínculos ao longo do tempo: ser demitida e
readmitida, ou trabalhar em duas empresas ao mesmo tempo. Por isso o CPF
passa a morar numa tabela própria (persons), com um registro por pessoa.
Cada vínculo (workers / clt_contracts) aponta para a pessoa. O banco
recusa dois vínculos da mesma pessoa, no mesmo empregador, com períodos
que se sobrepõem.

Contexto: No ADR-04, workers é a base dos tipos de vínculo (joined table
inheritance), ou seja, cada linha de workers é um VÍNCULO. Mas workers
guardava cpf com UNIQUE no banco inteiro. Consequência: uma pessoa só
podia ter um vínculo na vida do sistema.

Requisitos de negócio:

- Readmissão: a mesma pessoa volta ao mesmo empregador depois de uma
  rescisão. Cada passagem é um contrato novo, com matrícula, salário e
  verbas próprias.
- Múltiplos vínculos: a mesma pessoa pode ter dois contratos CLT
  simultâneos em empregadores diferentes.
- Auditoria por pessoa: regras como "readmissão em até 90 dias após
  dispensa sem justa causa" (indício de fraude ao FGTS, Portaria MTb
  384/1992, conferir vigência) precisam enxergar o histórico da pessoa
  inteira, não só de um contrato.

Decisão:

1. Nova tabela persons → id, public_id (UUID v7, ADR-03), cpf (UNIQUE,
   CHECK de 11 dígitos numéricos), name, created_at, updated_at.
2. workers ganha person_id (FK persons.id, NOT NULL) e perde cpf e name.
3. admission_date e termination_date saem de clt_contracts e sobem para
   workers. Motivo: todo tipo de vínculo (CLT, PJ, temporário) tem início
   e fim. E a regra de não sobreposição precisa estar na mesma tabela de
   person_id e employer_id, porque constraints do PostgreSQL não
   enxergam outra tabela.
4. Regras no banco:
   - CHECK termination_date IS NULL OR termination_date >= admission_date
   - EXCLUDE USING gist (person_id =, employer_id =,
     daterange(admission_date, termination_date, '[]') &&)
     termination_date NULL = vínculo ativo = intervalo aberto.
     Fronteira '[]': o dia da rescisão ainda pertence ao contrato antigo.
     Readmissão só a partir do dia seguinte.
5. Migration com migração de dados: um registro em persons para cada CPF
   existente (public_id gerado em Python, porque o PostgreSQL 16 não tem
   uuidv7() nativo), e as datas são copiadas de clt_contracts.

No ORM nada muda para quem usa CLTContract: contract.admission_date e
contract.termination_date continuam acessíveis por causa da herança.

Alternativas consideradas:
B. UNIQUE (employer_id, cpf, admission_date) em workers: simples, mas o
nome e o CPF se repetem a cada vínculo (podem divergir entre cópias) e
não impede períodos sobrepostos. Descartada.
C. Manter as datas em clt_contracts e copiar person_id e employer_id para
lá: duplica dados entre as tabelas da herança. Descartada.

Limitações:

- A exclusion constraint impede dois vínculos sobrepostos no MESMO
  empregador. A CLT não proíbe isso em todos os casos (funções e
  horários distintos), mas é raro e, neste sistema, tratado como erro de
  cadastro. Se surgir um caso real, revisar.
- O downgrade da migration falha se já houver readmissões (dois vínculos
  com o mesmo CPF), porque o esquema antigo não consegue representá-las.
  Isso é intencional: não há perda silenciosa de dados.
- O dígito verificador do CPF não é validado no banco, só o formato.
  Validação completa fica na camada de serviço e no pipeline de
  qualidade.
- Específico do PostgreSQL (btree_gist), mesma limitação do ADR-07.

Hipóteses a validar (tests/integration/test_person_contract.py):

- readmissão no dia seguinte à rescisão é aceita
- readmissão no próprio dia da rescisão é recusada (ExclusionViolation)
- novo vínculo enquanto há um ativo no mesmo empregador é recusado
- vínculos simultâneos em empregadores diferentes são aceitos
- CPF duplicado em persons é recusado (UniqueViolation)

Consequências:

- readmissão e múltiplos vínculos representáveis
- dados cadastrais da pessoa em um só lugar
- base para regras de auditoria por pessoa (ex: readmissão fraudulenta)

* um JOIN a mais (workers → persons) para obter nome e CPF
* datas do vínculo saem de clt_contracts: revisa a frase do ADR-05
  "termination_date permanece em clt_contracts"

Revisa: ADR-04 (campos da tabela base workers) e ADR-05 (local de
termination_date).
