# Lemmings Squad: Engenharia Agêntica Determinística, SDD e DDD no Google Antigravity

> **Da especificação à entrega auditada em ondas paralelas:** Como transformar o desenvolvimento assistido por IA de sessões ad-hoc de *vibe coding* em uma linha de montagem multi-agente determinística, orientada a especificações (SDD), alinhada ao Domain-Driven Design (DDD) e governada por validação *Zero-Trust*.

---

## 1. Introdução: O Fim do "Agente Monolítico"

À medida que modelos de linguagem assumem tarefas cada vez mais complexas na engenharia de software, equipes que utilizam um **único agente generalista** em uma longa sessão de chat invariavelmente esbarram em quatro gargalos estruturais:

1. **Degradação de Contexto (*Context Rot*):** Após dezenas de interações lendo arquivos, rodando comandos e corrigindo erros, a janela de contexto do agente fica poluída, levando a alucinações, esquecimento de requisitos da especificação original e regressões silenciosas.
2. **Viés de Autoavaliação (*Self-Grading Bias*):** Quando o mesmo agente que escreveu o código é encarregado de revisá-lo, ele tende a validar suas próprias premissas incorretas, deixar *stubs* (`TODO`, `pass`, retornos mockados) ou criar testes superficiais que apenas confirmam o código defeituoso.
3. **Execução Sequencial e Colisão de Escopo:** Um agente monolítico altera dezenas de arquivos ao mesmo tempo sem fronteiras claras de propriedade, acoplando camadas indevidamente e inviabilizando o paralelismo seguro.
4. **Memória Efêmera de Chat:** Decisões arquiteturais, planos de implementação e relatórios de qualidade ficam presos no histórico da conversa em vez de residirem como artefatos versionáveis e auditáveis no repositório.

O **Lemmings Squad** nasce para resolver exatamente esse problema no **Google Antigravity**. Inspirado no clássico jogo *Lemmings* — onde cada criatura possui uma habilidade estritamente especializada para abrir caminho, construir pontes, inspecionar barreiras e garantir que a tropa chegue ao destino —, este plugin transforma o ciclo de vida de desenvolvimento de software (SDLC) em uma **máquina de estados determinística operada por 7 agentes especializados**.

---

## 2. O Que é o Lemmings Squad? (Skills, Protocolo e Esquadrão)

O **Lemmings Squad** é um pacote nativo para o Google Antigravity composto por **3 Skills de orquestração e triagem**, **1 Regra de Protocolo Zero-Friction**, **7 Subagentes especializados**, **1 CLI (`lemmings`)** e **1 Sidecar reativo opcional (`lemmings-watcher`)**.

### 2.1. As Skills e o Protocolo

| Componente | Arquivo | Papel no Ecossistema |
| :--- | :--- | :--- |
| **`lemmings-intake`** | [`plugin/skills/lemmings-intake/SKILL.md`](plugin/skills/lemmings-intake/SKILL.md) | **Stage 0 (Triagem Adaptativa & Entrevista Grill-Me):** Avalia se o pedido precisa do esquadrão ou se é simples demais (**`DIRECT`** no fluxo nativo do Antigravity), entrevista o usuário sem perguntar o que o código já responde e sintetiza `.lemmings/runs/<run-id>/00-request-spec.md`. |
| **`lemmings-orchestrate`** | [`plugin/skills/lemmings-orchestrate/SKILL.md`](plugin/skills/lemmings-orchestrate/SKILL.md) | Skill principal que conduz a máquina de estados do ciclo de desenvolvimento (Stages 0 a 6, nos modos **`FAST_TRACK`** de 1 onda ou **`FULL_SQUAD`** multi-onda), com execução paralela, auditoria *Zero-Trust*, QA/AppSec com *Auto-Healing* e deploy em homologação. |
| **`lemmings-init`** | [`plugin/skills/lemmings-init/SKILL.md`](plugin/skills/lemmings-init/SKILL.md) | Skill de inicialização e descoberta automática do repositório. Detecta a stack, comandos de QA/build, sinais de infraestrutura/secrets (`deploy_signals`) e aciona a construção guiada de pipelines CI/CD. |
| **`lemmings-protocol`** | [`plugin/rules/lemmings-protocol.md`](plugin/rules/lemmings-protocol.md) | Regra de governança que garante **UX Zero-Friction** (o usuário interage apenas em linguagem natural, com ou sem spec prévia), triagem de complexidade (**Stage 0**), padrão **File-First** e propriedade estrita de arquivos em execuções paralelas. |

### 2.2. Os 7 Agentes do Esquadrão

Cada agente opera sob o princípio de **Privilégio Mínimo de Ferramentas e Escopo**: agentes de leitura e auditoria são fisicamente impedidos de alterar o código-fonte da aplicação, enquanto agentes construtores só podem tocar nos arquivos alocados para sua tarefa.

| Agente | Papel no Jogo Clássico | Responsabilidade na Engenharia | Permissão no Código da App | Artefato Gerado em `.lemmings/` |
| :--- | :--- | :--- | :--- | :--- |
| **[`lemming-commander`](plugin/agents/lemming-commander.md)** | *Commander / Blocker* | **Tech Lead & Orquestrador:** Gerencia a máquina de estados, elabora o plano arquitetural, modela o DAG de tarefas em ondas e coordena os subagentes. | Orquestração | `00-run-status.json`, `02-implementation-plan.md`, `03-backlog.json`, `03-backlog.md`, `08-final-summary.md` |
| **[`lemming-scout`](plugin/agents/lemming-scout.md)** | *Scout / Climber* | **Explorador de Spec e Arquitetura:** Lê profundamente a especificação e todos os documentos/links referenciados, mapeia a arquitetura, descobre comandos de QA e analisa colisões de arquivos. | **100% Read-Only** | `01-scout-report.md` *(ou `01-scout-report-<scope>.md`)* |
| **[`lemming-builder`](plugin/agents/lemming-builder.md)** | *Builder (Construtor de Pontes)* | **Desenvolvedor Paralelo de Tasks + Testes Unitários:** Implementa uma única task do backlog em paralelo com outros Builders, escreve testes unitários e executa o `verification_cmd`. | **Restrito a `target_files` e `test_files` da Task** | `04-wave-<W>-builder-<TASK_ID>.md` |
| **[`lemming-inspector`](plugin/agents/lemming-inspector.md)** | *Inspector (Wave Gate)* | **Auditor Independente Zero-Trust:** Audita o `git diff` da onda, caça `TODO`s/*stubs*/falta de *wiring*, avalia a qualidade real dos testes e reexecuta o `verification_cmd`. | **100% Read-Only** | `05-wave-<W>-inspector-attempt-<A>.md` |
| **[`lemming-bomber`](plugin/agents/lemming-bomber.md)** | *Bomber (Teste de Carga/Impacto)* | **Especialista de QA Global, Regressão & AppSec:** Roda build, lint, typecheck, testes de regressão globais e varredura SAST/OWASP Top 10/CWE em todo o repositório. | **100% Read-Only** | `06-bomber-qa-security-attempt-<A>.md` |
| **[`lemming-floater`](plugin/agents/lemming-floater.md)** | *Floater (Pouso Seguro)* | **Especialista de Deploy Homolog/Teste & Smoke Test:** Executa *pre-flight checks* de credenciais/secrets, realiza o deploy em ambiente de validação (nunca em produção!) e roda *smoke tests*. | Execução de Deploy/Smoke | `07-floater-deploy-<env>.md` |
| **[`lemming-basher`](plugin/agents/lemming-basher.md)** | *Basher (Escavador de Túneis)* | **Arquiteto de CI/CD & Consultor de Deploy:** Escaneia variáveis de ambiente/secrets no código, gera `Dockerfile`/`firebase.json`/Git Hooks e constrói esteiras no GitHub Actions, GitLab CI ou Cloud Build. | Infra & Workflows CI/CD | `.lemmings/cicd-pipeline-report.md` + Workflows CI/CD |

---

## 3. Arquitetura do Fluxo de Execução (Stage 0 Adaptativo + Máquina de Estados `00` a `08`)

Você **não precisa ter uma especificação escrita previamente** para usar o Lemmings Squad. O ciclo começa no **Stage 0 (`lemmings-intake`)**, que inspeciona o código primeiro (*Codebase First, Questions Second*), classifica a complexidade da alteração e decide entre 3 modos de atendimento:

1. **Modo `DIRECT` (Fluxo Nativo do Antigravity — Sem Lemmings):** Se a alteração for localizada e de baixo risco ($\le 3$ arquivos, $\le 100$ linhas, sem mudança de contrato entre módulos), o agente executa diretamente no fluxo normal do Antigravity sem overhead de subagentes e registra o evento leve (`record-direct`) para o dashboard.
2. **Modo `FAST_TRACK` (Lemmings Enxuto — 1 Onda + *Fused Final Gate*):** Para *bugfixes* ou pequenas features contidas em um módulo (2–5 arquivos), pula o `lemming-scout` e funde `Inspector` + `Bomber` em um único **Fused Final Gate** (evitando reexecutar os mesmos testes 3 vezes).
3. **Modo `FULL_SQUAD` (Lemmings Completo — *DAG Ready-Queue* + `run_workflow`):** Para features multi-camada (DDD), refatorações estruturais ou fluxos críticos de segurança, conduz a entrevista **`Grill-Me`**, despacha `lemming-scout` (`flash`) e executa o DAG via **`lemmings_workflow.py`** com *Model Tiering* e *short-circuit* determinístico de deploy.

```mermaid
flowchart TD
    Req["💬 Pedido no Chat ou 📄 Spec<br/>(Feature, Alteração ou Bugfix)"] --> Stage0{"<b>Stage 0: Triagem & Grill-Me</b><br/>(lemmings-intake: Codebase Pre-Check)"}
    Stage0 -- "Trivial / 1-2 arquivos<br/>(Modo DIRECT)" --> Direct["⚡ <b>Fluxo Nativo Antigravity</b><br/>Executa o mínimo necessário + teste local<br/>(Sem overhead de subagentes)"]
    Stage0 -- "Fast-Track ou Full Squad<br/>(Entrevista Grill-Me se necessário)" --> Stage1["<b>Stage 1: Spec Sintetizada & Planejamento</b><br/>00-run-status.json + 00-request-spec.md<br/>🔍 lemming-scout → 01-scout-report.md (Full)<br/>📐 lemming-commander → 02-implementation-plan.md"]
    Stage1 --> Gate1{"🚦 Human Approval Gate<br/>(Plano Aprovado?)"}
    Gate1 -- "Ajustes solicitados" --> Stage1
    Gate1 -- "'Aprovado, pode seguir'" --> Stage2["<b>Stage 2: Backlog DAG & Waves</b><br/>📋 03-backlog.json & 03-backlog.md<br/>(Validação de Grafo Acíclico e Colisão de Arquivos)"]
    Stage2 --> Stage3["<b>Stage 3: Construção Paralela (Wave W)</b><br/>👷 lemming-builder (xN em paralelo)<br/>Implementação + Testes Unitários → 04-wave-W-builder-TASK.md<br/>Status: DEV_DONE"]
    Stage3 --> Stage4["<b>Stage 4: Auditoria Zero-Trust (Wave Gate)</b><br/>🕵️ lemming-inspector + verify_wave.py<br/>05-wave-W-inspector-attempt-A.md"]
    Stage4 --> GateWave{"Wave Gate Passou?"}
    GateWave -- "FAILED_VALIDATION (Retry ≤ 3)" --> Stage3
    GateWave -- "PASSED (Mais Waves?)" --> Stage3
    GateWave -- "ALL_WAVES_VERIFIED" --> Stage5["<b>Stage 5: QA Global, Regressão & AppSec</b><br/>💣 lemming-bomber + run_bomber_checks.py<br/>06-bomber-qa-security-attempt-A.md"]
    Stage5 --> GateQA{"QA & Security Passou?"}
    GateQA -- "FAILED (Auto-Healing: Cria Hotfix Wave ≤ 2)" --> Stage3
    GateQA -- "PASSED (06_QA_SECURITY_PASSED)" --> Stage6["<b>Stage 6: Deploy Condicional & Fechamento</b><br/>🪂 lemming-floater → 07-floater-deploy-env.md<br/>🏁 lemming-commander → 08-final-summary.md"]
```

---

## 4. Como isto se relaciona às Boas Práticas de Desenvolvimento Agêntico

O design do **Lemmings Squad** materializa os padrões mais avançados da **Engenharia de Software Agêntica (*Agentic Software Engineering*)**:

### 4.1. Isolamento de Contexto e Especialização de Papéis (*Context Isolation*)
Em vez de um agente acumular dezenas de milhares de tokens tentando explorar, planejar, programar, testar e fazer deploy na mesma janela de contexto, o `lemming-commander` delega cada etapa via `invoke_subagent` para subagentes com janelas de contexto limpas e instruções cirúrgicas:
- O **`lemming-scout`** foca 100% em leitura profunda e mapeamento arquitetural;
- Cada **`lemming-builder`** recebe apenas o contexto necessário para a sua `TASK-ID` específica;
- O **`lemming-inspector`** analisa friamente o código entregue na onda sem carregar o viés cognitivo das tentativas e erros durante a codificação.

### 4.2. Padrão *File-First* como Memória de Longo Prazo Determinística
Conversas de chat são voláteis; arquivos em disco são contratos duráveis. Todo estágio do Lemmings Squad persiste seu estado em arquivos numerados (`00` a `08`) validados por JSON Schemas ([`schemas/backlog.schema.json`](schemas/backlog.schema.json)).
Se a sessão do desenvolvedor for fechada no meio da Onda 2, basta abrir um novo chat e dizer *"Pode continuar com o Lemmings"*: a skill lê `00-run-status.json` e retoma exatamente do ponto onde parou, sem perder nenhuma evidência.

### 4.3. Validação Adversarial *Zero-Trust* (`DEV_DONE` $\neq$ `VERIFIED`)
Uma das regras mais importantes do protocolo ([`lemmings-protocol.md`](plugin/rules/lemmings-protocol.md)) é a **Governança de Status**:
- Um `lemming-builder` **jamais** tem permissão para marcar sua própria tarefa como `VERIFIED`. O teto de um construtor é `DEV_DONE` (uma alegação de término, não uma prova).
- Somente o `lemming-inspector`, operando em modo *read-only* sobre o código da aplicação e apoiado pelo script determinístico `verify_wave.py`, pode promover uma tarefa para `VERIFIED` ou reprová-la como `FAILED_VALIDATION` com feedback acionável de linha e arquivo.

### 4.4. Paralelismo Seguro com Auto-Particionamento & *DAG Ready-Queue* (v0.3)
Para maximizar o paralelismo e eliminar gargalos de latência (*tail latency*):
1. **Zero Colisões na Mesma Onda (`auto_partition`):** O `state_manager.py validate-backlog` detecta automaticamente qualquer interseção de `target_files` e `test_files` na mesma onda e **auto-particiona** as tarefas conflitantes em ondas sequenciais (`isolation_mode: "inherit"`), eliminando merges arriscados de worktree.
2. **Escalonamento por *DAG Ready-Queue* (`next-ready-tasks`):** Em vez de bloquear toda a Wave 2 esperando uma task lenta ou em retry da Wave 1, qualquer task `PENDING` cujas `depends_on` estejam `VERIFIED` e sem conflito de arquivos com tasks ativas é despachada imediatamente.
3. **Ownership Auditado via `git diff` Real:** O `verify_wave.py` compara o `git diff` contra o baseline da run, bloqueando qualquer edição fora de `target_files ∪ test_files` (`ownership_violations`) e escaneando anti-patterns apenas nas linhas adicionadas (`+`) — evitando falsos positivos em `TODO`s legados ou atributos UI (`<input placeholder="..." />`).
4. **Orquestração Determinística via `run_workflow` (`lemmings_workflow.py`) + Integração Nativa com Cerberus Gate:** O loop pós-aprovação roda em Python nativo com *Model Tiering* (**`flash` na 1ª tentativa do Builder $\rightarrow$ `pro` automático em retries ou tasks complexas**; `pro` para Inspector/Bomber; `flash` para Scout/Floater), relatórios intermediários compactos em JSON, **Fused Final Gate** (`Inspector` + `Bomber` combinados no lote final), **Cerberus Three-Headed Gate** opcional (`qa.cerberus_gate: "auto"` — carrega automaticamente os checklists de Segurança, Performance e Arquitetura do plugin Cerberus se instalado localmente, com *graceful fallback* caso ausente, mapeando `BLOCKED` $\rightarrow$ *Auto-Healing* e `APPROVED_WITH_WARNINGS` $\rightarrow$ ressalvas no `08-final-summary.md`), checks paralelos via `ThreadPoolExecutor` e **Short-Circuit Determinístico do Floater** (`evaluate-deploy`).
5. **Bloqueio Atômico:** Todas as atualizações em `03-backlog.json` passam por `state_manager.py` com bloqueio de sistema operacional (`fcntl.flock`) + escrita atômica (`os.replace`).

### 4.5. *Self-Healing Loops* com *Circuit Breakers*
Sistemas autônomos precisam saber se autocorrigir, mas também precisam saber quando parar:
- **No nível da Onda (Stage 4):** Se uma tarefa reprova na auditoria do `lemming-inspector`, apenas as tarefas com `FAILED_VALIDATION` são reenviadas ao `lemming-builder` (até `max_task_retries`, padrão `3`).
- **No nível do Repositório (Stage 5):** Se os testes unitários isolados passaram, mas a integração global ou o scanner de segurança do `lemming-bomber` detectou uma quebra ou vulnerabilidade OWASP/CWE, o `lemming-commander` cria automaticamente uma **Hotfix Wave** (`add-hotfix-wave`), aciona Builder + Inspector para corrigi-la e reexecuta o Bomber (até `max_qa_retries`, padrão `2`). Se o limite for atingido, o **Circuit Breaker** interrompe a execução e escala para o humano com diagnóstico completo.

---

## 5. Recomendação de Uso: Sistemas Modulares com SDD e Domain-Driven Design (DDD)

O **Lemmings Squad** atinge seu potencial máximo quando combinado com **Specification-Driven Development (SDD)** e **Domain-Driven Design (DDD)** em arquiteturas modulares (Monolitos Modulares, Arquitetura Hexagonal / Ports & Adapters, Clean Architecture ou Microsserviços).

### Por que SDD + DDD + Lemmings Squad formam a combinação ideal?

No **SDD**, a especificação é a fonte primária da verdade antes do código. No **DDD**, o software é modelado em torno de **Contextos Delimitados (*Bounded Contexts*)**, **Linguagem Ubíqua (*Ubiquitous Language*)**, **Agregados (*Aggregates*)**, **Objetos de Valor (*Value Objects*)** e **Eventos de Domínio (*Domain Events*)**, mantendo o núcleo de domínio desacoplado da infraestrutura.

Essa separação arquitetural resolve o maior desafio do desenvolvimento multi-agente: **como dividir o trabalho entre vários agentes em paralelo sem acoplamento caótico**.

```mermaid
flowchart LR
    subgraph SDD["1. Especificação SDD + DDD"]
        SpecDoc["📄 Spec da Feature<br/>• Linguagem Ubíqua<br/>• Invariantes do Agregado<br/>• Contratos / Eventos<br/>• Critérios de Aceite"]
    end

    subgraph Waves["2. Topologia de Waves (03-backlog.json)"]
        W1["<b>Wave 1: Domain Core & Contracts</b><br/>Entidades, Value Objects,<br/>Domain Events, Interfaces de Repo"]
        W2["<b>Wave 2: Application / Use Cases (Paralelo)</b><br/>👷 Builder A: Command Handler 1<br/>👷 Builder B: Command Handler 2<br/>👷 Builder C: Query / Projection"]
        W3["<b>Wave 3: Infrastructure Adapters (Paralelo)</b><br/>👷 Builder D: Persistência / ORM<br/>👷 Builder E: Controller HTTP / gRPC<br/>👷 Builder F: Message Broker Adapter"]
        W4["<b>Wave 4: Composition Root & E2E</b><br/>👷 Builder G: DI Wiring & Testes de Integração"]
        W1 --> W2 --> W3 --> W4
    end

    SpecDoc --> W1
```

### 5.1. Como Estruturar suas Specs SDD Orientadas a Domínio
Para extrair o melhor do `lemming-scout` (que segue recursivamente todos os links `@arquivo` e `[link](path)`), organize suas especificações refletindo os *Bounded Contexts* do seu sistema:

```text
docs/
├── architecture/
│   ├── ubiquitous-language.md       # Glossário da Linguagem Ubíqua do Domínio
│   └── context-map.md               # Mapa de Contextos e Contratos de Integração
└── specs/
    ├── billing/
    │   └── 2026-10-invoice-issuance.spec.md
    └── ordering/
        └── 2026-10-order-cancellation.spec.md
```

Dentro de cada arquivo `.spec.md`, referencie explicitamente o glossário ou contratos do módulo e declare:
1. **Contexto Delimitado (*Bounded Context*) e Linguagem Ubíqua aplicável.**
2. **Regras de Negócio e Invariantes dos Agregados** (o que nunca pode ser inválido no domínio).
3. **Casos de Uso (Application Ports)** — entradas, saídas e exceções de domínio esperadas.
4. **Adaptadores de Infraestrutura Impactados** (rotas, tabelas/índices, filas).
5. **Cenários de Teste (Given / When / Then)** que serão convertidos diretamente em `acceptance_criteria` no `03-backlog.json`.

### 5.2. A Topologia Recomendada de 4 Ondas (Waves) para DDD

Ao revisar o `02-implementation-plan.md` no *Approval Gate*, oriente (ou aprove) a divisão em ondas seguindo as camadas concêntricas do DDD:

1. **Wave 1 — Núcleo de Domínio e Contratos (*Foundation Wave*):**
   - **O que entra:** *Entities*, *Aggregates*, *Value Objects*, *Domain Exceptions*, *Domain Events* e as interfaces puras (*Ports* / *Repository Interfaces*).
   - **Por que na Wave 1:** Como todas as camadas externas dependem dos tipos e contratos do domínio, consolidar e auditar (`VERIFIED`) a Wave 1 primeiro garante que a Linguagem Ubíqua e as invariantes de negócio estejam cravadas e testadas com testes unitários puros (rápidos e zero I/O) antes que os casos de uso sejam distribuídos em paralelo.
2. **Wave 2 — Camada de Aplicação / Casos de Uso (*High-Parallelism Wave*):**
   - **O que entra:** *Use Cases*, *Command Handlers*, *Query Handlers* e *Domain Event Handlers* em arquivos separados (`src/modules/<context>/application/use-cases/...`).
   - **Por que na Wave 2:** Como os contratos da Wave 1 já existem e cada Caso de Uso reside em seu próprio arquivo (`target_files` + `test_files` totalmente disjuntos), o `lemming-commander` pode disparar **vários `lemming-builder` simultaneamente**, multiplicando a velocidade de entrega sem risco de conflito de merge.
3. **Wave 3 — Adaptadores de Infraestrutura e Entrada (*Parallel Adapters Wave*):**
   - **O que entra:** Repositórios concretos (SQL/NoSQL), clientes de APIs externas, consumidores de filas e *Controllers* REST/GraphQL/gRPC.
   - **Por que na Wave 3:** Um Builder pode implementar o repositório SQL enquanto outro implementa o Controller HTTP em paralelo, ambos programando contra as abstrações já validadas nas Waves 1 e 2.
4. **Wave 4 — *Composition Root*, *Wiring* de Módulo e Testes de Integração:**
   - **O que entra:** Registro no container de Injeção de Dependência (DI), exportação na fachada pública do módulo (`index.ts` / `__init__.py`), migrações e testes de integração entre camadas.
   - **Por que na Wave 4:** Concentra o toque em arquivos compartilhados de configuração/roteamento em uma única onda final, eliminando disputas de arquivo durante as Waves 2 e 3.

> [!TIP]
> **Escalando em Monorepos ou Múltiplos Bounded Contexts:** Quando uma especificação cruza mais de um *Bounded Context* (ex.: `ordering` emitindo um evento consumido por `billing`), o `lemming-commander` pode despachar múltiplos `lemming-scout` com escopos dedicados (`01-scout-report-ordering.md` e `01-scout-report-billing.md`), mantendo o reconhecimento de cada domínio enxuto e altamente preciso.

---

## 6. Benefícios Tangíveis: Documentação, Codificação e Testes

Adotar o **Lemmings Squad** em conjunto com SDD e DDD transforma a qualidade da engenharia em três pilares fundamentais:

### 📚 6.1. Benefícios para a Documentação (*Living & Auditable Architecture*)

| Problema Comum com IA | Como o Lemmings Squad Resolve |
| :--- | :--- |
| Documentação desatualizada ou inexistente após a entrega do código. | **Documentação *File-First* nativa:** Cada execução gera automaticamente um dossiê completo em `.lemmings/runs/<run-id>/` (`01` a `08`). |
| Falta de registro do *porquê* uma decisão técnica foi tomada. | O **`01-scout-report.md`** registra o diagnóstico arquitetural pré-código, e o **`02-implementation-plan.md`** funciona como um **ADR (Architecture Decision Record)** aprovado antes da implementação. |
| Perda da Linguagem Ubíqua (DDD) entre o produto e o código. | O `lemming-scout` lê recursivamente a especificação SDD e os glossários referenciados, propagando os termos exatos do domínio para o plano (`02`), para o backlog (`03`) e para os critérios de auditoria (`05`). |
| Revisões de Pull Request lentas e às cegas. | O **`08-final-summary.md`** e o **`03-backlog.md`** entregam ao revisor humano um mapa completo das ondas executadas, arquivos alterados por tarefa, evidências de testes e vereditos de segurança. |

### 💻 6.2. Benefícios para a Codificação (*Clean, Modular & Deterministic Code*)

| Problema Comum com IA | Como o Lemmings Squad Resolve |
| :--- | :--- |
| Agente alterando arquivos fora de escopo e quebrando módulos vizinhos. | **Propriedade Estrita de Arquivos (`target_files`):** O `lemming-builder` é proibido de tocar em qualquer arquivo não listado na sua task, preservando o encapsulamento dos módulos DDD. |
| Código incompleto com `TODO`, `FIXME`, funções vazias ou retornos *mockados*. | **Política *Zero Stubs* + Auditoria Zero-Trust:** O `lemming-inspector` executa `verify_wave.py` e inspeciona o `git diff`, reprovando imediatamente qualquer implementação incompleta ou sem *wiring* real. |
| Lentidão ao implementar features grandes com muitos casos de uso. | **Execução Concorrente em Ondas (Waves):** Múltiplos `lemming-builder` codificam casos de uso e adaptadores independentes em paralelo, reduzindo drasticamente o tempo de ciclo (*lead time*). |
| Vazamento de credenciais ou vulnerabilidades de segurança introduzidas por IA. | **Scanner Semântico e Estático no Stage 5:** O `lemming-bomber` audita todo o código modificado contra o OWASP Top 10 e CWEs (injeção, segredos hardcoded, quebra de controle de acesso) antes de liberar o fechamento da run. |

### 🧪 6.3. Benefícios para os Testes (*Multi-Layered Zero-Trust Testing*)

No Lemmings Squad, **testes não são uma etapa opcional pós-código** — eles são parte estrutural do contrato de cada tarefa no Grafo Acíclico Dirigido (`03-backlog.json`):

1. **Design Orientado a Testes desde o Backlog (Stage 2):**
   Nenhuma tarefa passa pela validação de schema (`backlog.schema.json`) sem definir explicitamente seus `test_files`, `acceptance_criteria` verificáveis e um comando determinístico `verification_cmd`.
2. **Testes Unitários de Domínio Puros e Rápidos (Stage 3 — `lemming-builder`):**
   Cada Builder é obrigado a criar ou atualizar os testes em `test_files` cobrindo o *happy path*, casos limites (*edge cases*) e invariantes de domínio, e só pode declarar `DEV_DONE` após comprovar `exit code 0` no `verification_cmd`.
3. **Auditoria Semântica Contra "Testes Falsos" (Stage 4 — `lemming-inspector`):**
   Agentes comuns costumam trapacear quando um teste falha — comentando asserções, fazendo `assert True` ou mockando a própria classe que deveria ser testada. O `lemming-inspector` lê o código dos testes em `test_files` especificamente para barrar testes superficiais e reexecuta o `verification_cmd` de forma independente.
4. **Regressão Global e Auto-Healing (Stage 5 — `lemming-bomber`):**
   Mesmo que todas as tarefas passem isoladamente, a integração entre módulos pode falhar. O `lemming-bomber` executa a bateria completa do repositório (`lint`, `typecheck`, `unit_test`, `integration_test`, `security_scan`, `build`) e, se encontrar qualquer regressão entre módulos, dispara automaticamente uma **Hotfix Wave** para corrigir o problema e adicionar o teste de regressão correspondente.
5. **Validação Pós-Deploy em Homologação (Stage 6 — `lemming-floater`):**
   Quando configurado, o fluxo fecha o ciclo executando *smoke tests* reais sobre o ambiente de `test`/`staging` recém-atualizado.

---

## 7. Guia Prático: Instalação e Como Usar

### 7.1. Instalação em 1 Comando

Na raiz deste repositório, execute:

```bash
./install.sh
```

Opções adicionais de instalação:
- `./install.sh --with-watcher`: Instala também o Sidecar reativo `lemmings-watcher` em `~/.gemini/config/sidecars/lemmings-watcher` (monitora mudanças em `.lemmings/runs/*/00-run-status.json` e dispara lembretes automáticos via `agentapi`).
- `./install.sh --target-repo /caminho/do/projeto`: Instala os agentes e skills localmente dentro de `_agents/` no repositório alvo.
- `./uninstall.sh`: Remove o plugin, o sidecar e o binário CLI de forma limpa.

---

### 7.2. Uso via Chat do Antigravity (Experiência *Zero-Friction*)

Você nunca precisa decorar nomes de scripts internos (`state_manager.py`, `verify_wave.py`) ou códigos de etapas (`00`..`08`). Basta conversar naturalmente no chat do Antigravity:

1. **Inicializar o Lemmings e/ou configurar CI/CD em um projeto:**
   > *"Inicialize o Lemmings neste projeto"*
   > *"Configure o pipeline de CI e CD deste projeto com o Lemmings"*
   *(O `lemmings-init` analisa sua stack, detecta variáveis de ambiente/secrets no código e oferece a configuração guiada com o `lemming-basher`).*

2. **Pedir uma Alteração ou Bugfix Conversacionalmente (Sem Spec Prévia) ou Executar uma Spec Formal:**
   > *"Quero alterar a regra de expiração do token de refresh e adicionar bloqueio após 5 tentativas"*
   > *"Use o Lemmings para implementar a especificação em `docs/specs/billing/invoice-issuance.spec.md`"*
   *(No Stage 0, se for algo trivial, o Antigravity resolve direto (`DIRECT`). Se exigir o esquadrão e não houver spec, o `lemming-commander` investiga o código, entrevista você estilo `Grill-Me` sobre decisões abertas, gera `00-request-spec.md` + `02-implementation-plan.md` e apresenta para aprovação).*

3. **Aprovar o Plano ou Retomar uma Run de Onde Parou:**
   > *"Aprovado, pode seguir com o Lemmings"*
   > *"Pode continuar com o Lemmings"*
   *(A máquina de estados detecta automaticamente o estágio atual em `00-run-status.json` e executa as Waves de Builders + Inspector, o QA/AppSec do Bomber, o Deploy condicional do Floater e gera o `08-final-summary.md`).*

---

### 7.3. Uso via Terminal CLI (`lemmings`)

Para automação via terminal, scripts ou integração externa, utilize o utilitário CLI instalado em `~/.local/bin/lemmings` ([`bin/lemmings`](bin/lemmings)):

```bash
# 1. Auto-descobrir stack e gerar .lemmings/config.yaml + templates customizáveis
lemmings init-config --workspace /caminho/do/projeto --with-templates

# 2. Gerar/atualizar incrementalmente esteira de CI + CD e scaffolding de infra
lemmings init-config --workspace /caminho/do/projeto --with-ci --with-cd \
  --cloud-target cloud-run \
  --scaffold-infra \
  --deploy-staging-cmd "npm run deploy:staging" \
  --smoke-staging-cmd "curl -sf https://staging.exemplo.internal/health"

# 3. Consultar o status detalhado da run atual (ondas, tasks, QA e artefatos)
lemmings status --workspace /caminho/do/projeto

# 4. Aprovar o 02-implementation-plan.md diretamente via terminal
lemmings approve --workspace /caminho/do/projeto

# 5. Disparar uma nova run via agentapi com deploy final em staging
lemmings run docs/specs/spec.md --workspace /caminho/do/projeto --deploy staging

# 6. Abrir o Dashboard Local do Desenvolvedor (ou exportar HTML estático / JSON consolidando todos os projetos)
lemmings dashboard --workspace /caminho/do/projeto --all-workspaces
lemmings dashboard --workspace /caminho/do/projeto --export-html .lemmings/dashboard.html
```

---

### 7.4. Dashboard Local do Desenvolvedor & Diagnóstico do Ciclo de Vida da Spec (`lemmings dashboard`)

O **Lemmings Squad** inclui um **Dashboard Web Local 100% nativo** ([`dashboard_server.py`](plugin/skills/lemmings-orchestrate/scripts/dashboard_server.py)) que consolida as entregas e métricas de qualidade de IA sem exigir nenhuma dependência externa (`pip` ou `npm` adicionais — utiliza apenas a biblioteca padrão do Python 3).

#### Pré-requisitos para o Dashboard funcionar
1. **Python 3.9+** instalado no sistema.
2. Ter executado `./install.sh` (que instala o binário `~/.local/bin/lemmings` e inicializa o registro global de projetos em `~/.lemmings/workspaces.json`).
   - *Dica:* Certifique-se de que `~/.local/bin` está no seu `PATH` (`export PATH="$HOME/.local/bin:$PATH"`), ou execute diretamente via `./bin/lemmings dashboard`.
3. Sempre que uma run (`init-run` / `finalize-run`) ou uma alteração direta (`record-direct`) é executada em qualquer repositório, o caminho desse projeto é registrado automaticamente em `~/.lemmings/workspaces.json` e o índice `.lemmings/telemetry/runs-index.jsonl` é atualizado.

#### Como Acessar o Dashboard

```bash
# Opção 1: Subir o servidor web local para o repositório atual (abre http://127.0.0.1:8765 automaticamente no navegador)
lemmings dashboard

# Opção 2: Consolidar TODOS os repositórios locais em que você já usou o Lemmings (com filtro por projeto na interface)
lemmings dashboard --all-workspaces

# Opção 3: Rodar em uma porta específica sem tentar abrir o navegador automaticamente (ideal para SSH / Cloudtop / containers)
lemmings dashboard --all-workspaces --host 127.0.0.1 --port 9000 --no-browser

# Opção 4: Gerar um arquivo HTML estático autocontido (1 único arquivo .html pronto para abrir ou compartilhar)
lemmings dashboard --workspace /caminho/do/projeto --all-workspaces --export-html ./lemmings-dashboard.html

# Opção 5: Obter todas as métricas e linhagens em JSON puro (para scripts, CI ou integrações)
lemmings dashboard --workspace /caminho/do/projeto --all-workspaces --json
```

#### O que o Dashboard mede e exibe para o Desenvolvedor / Gestor

| Métrica / Visão no Dashboard | O que significa e como é calculada |
| :--- | :--- |
| **Stories / Specs (*First-Time-Right — FTR*)** | Percentual de especificações/stories que foram concluídas na **1ª execução** sem exigir revisões de plano, sem gerar corridas posteriores de refinamento/bugfix e sem exigir edição manual do código pelo dev após a run. |
| **Taxa de Recusa de Sugestões da IA (`Grill-Me` & Plano)** | Mede quantas recomendações `(Recommended)` feitas pela IA durante a entrevista `Grill-Me` foram recusadas/alteradas pelo dev (`suggestions_rejected / suggestions_offered`), além de quantas vezes o dev pediu ajustes no `02-implementation-plan.md` antes de aprovar (`plan_revisions`). |
| **Linhagem de Iterações & Bugs Pós-Spec (`spec_lineage_id`)** | Agrupa automaticamente a entrega inicial (`initial_delivery`) com qualquer execução posterior na mesma spec ou nos mesmos arquivos, separando **Refinamentos de Escopo** (`spec_refinement`) de **Correções de Bugs Pós-Entrega** (`post_delivery_bugfix` — inclusive fixes rápidos feitos no modo `DIRECT`). |
| **Qualidade Zero-Trust Interna (`Inspector` & `Bomber`)** | Mostra a taxa de tasks aprovadas de primeira pelo `lemming-inspector` (`first_pass_inspector_rate`) sem precisar de retries do `lemming-builder`, e quantas *Hotfix Waves* foram acionadas pelo `lemming-bomber`. |
| **Retrabalho Manual no Git (`Human Code Churn`)** | Compara os hashes SHA-256 dos arquivos no exato momento em que os agentes finalizaram a entrega (`delivered_file_hashes`) com o estado atual no repositório, identificando se o dev precisou editar arquivos manualmente após o término da run (`human_modified_files`). |
| **Dossiê "O Que Foi Criado & Como Foi Resolvido"** | Linha do tempo interativa de cada Spec mostrando todas as execuções da linhagem (`full`, `fast_track` e `direct`), o resumo da solução implementada, as tarefas por onda e os arquivos impactados. |

---

## 8. Estrutura dos Artefatos Gerados por Run (`.lemmings/`)

Cada execução mantém uma trilha de auditoria clara e determinística dentro do repositório alvo:

```text
.lemmings/
├── config.yaml                                    # Configuração de QA, retries e política de deploy
├── config.json                                    # Espelho JSON da configuração
├── cicd-pipeline-report.md                        # Relatório de CI/CD e Pre-Flight gerado pelo lemming-basher
├── telemetry/
│   ├── runs-index.jsonl                           # Índice canônico de runs, linhagem de specs e KPIs (Enterprise-Ready)
│   └── direct-runs.jsonl                          # Histórico de alterações simples resolvidas no modo DIRECT
├── templates/                                     # (Opcional) Templates customizados de relatórios 00..08
└── runs/
    └── 20261006-invoice-issuance/
        ├── 00-run-status.json                     # Estado global, linhagem da spec, recusas Grill-Me e hashes Git
        ├── 00-request-spec.md                     # (Opcional) Spec sintetizada a partir da entrevista Grill-Me
        ├── 01-scout-report.md                     # Diagnóstico profundo da spec, arquitetura e impactos
        ├── 02-implementation-plan.md              # Plano arquitetural e estratégia de Waves (Human Gate)
        ├── 03-backlog.json                        # DAG determinístico de Waves e Tasks (validado por schema)
        ├── 03-backlog.md                          # Visualização legível do Backlog e progresso das tasks
        ├── 04-wave-1-builder-TASK-01.md           # Relatório de implementação e testes unitários da TASK-01
        ├── 05-wave-1-inspector-attempt-1.md       # Auditoria Zero-Trust da Wave 1 (Wave Gate)
        ├── 06-bomber-qa-security-attempt-1.md     # Relatório global de Build, Testes de Regressão e AppSec
        ├── 07-floater-deploy-staging.md           # Relatório de Pre-Flight, Deploy em Staging e Smoke Test
        └── 08-final-summary.md                    # Dossiê executivo final consolidado da entrega
```

---

## 9. Verificação e Testes Automatizados do Pacote

Para validar os scripts da máquina de estados, o verificador Zero-Trust de ondas, o scanner de QA/segurança e o inicializador de CI/CD deste repositório, execute:

```bash
python3 -m unittest discover -s tests -v
```
