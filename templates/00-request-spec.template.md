---
run_id: "{{RUN_ID}}"
step: "00-request-spec"
execution_mode: "{{EXECUTION_MODE}}" # fast_track | full
source_type: "synthesized_from_interview" # synthesized_from_interview | direct_prompt
created_at: "{{CREATED_AT}}"
---

# Especificação Sintetizada: {{TITLE}}

## 1. Pedido Original e Objetivo
{{ORIGINAL_REQUEST_AND_GOAL}}

## 2. Contexto Descoberto no Código (Codebase Pre-Check)
- **Módulos / Camadas Afetadas:** {{IMPACTED_MODULES}}
- **Comportamento Atual Observado:** {{CURRENT_BEHAVIOR}}

## 3. Decisões Confirmadas (Entrevista Grill-Me)
{{CONFIRMED_DECISIONS}}

## 4. Escopo da Alteração
### O que entra (In-Scope)
{{IN_SCOPE_ITEMS}}

### O que NÃO entra (Out-of-Scope / Guardrails)
{{OUT_OF_SCOPE_ITEMS}}

## 5. Critérios de Aceite Verificáveis (Given / When / Then)
- **[AC-01]:** {{ACCEPTANCE_CRITERION_1}}
