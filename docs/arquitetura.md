# Decisões de arquitetura e intervenção humana

> Next AI — Grupo OLX | Versão documental: 15/12/2026 | Escopo: protótipo com dados fictícios

## 1. Problema, objetivos e restrições

O time financeiro recebe pedidos de comprovantes por CSV, Slack e e-mail, muitas vezes sem data, valor ou fornecedor inequívoco. A solução propõe **triagem automatizada e recomendação de atendimento**, sem efetuar envio real de comprovantes. O contrato de saída é restrito a `enviar`, `pedir_informacao` ou `escalar`.

**Critério prioritário:** recomendar `enviar` requer tanto correspondência confiável de pagamento quanto permissão válida. As seis regras da política são implementadas fora do modelo de linguagem. Uma recomendação no CSV **não comprova autenticação real nem equivale a entrega do documento**.

## 2. Arquitetura implementada

```mermaid
flowchart LR
  subgraph Dados[Ingestão e qualidade]
    A[XML / TXT / XLSX] --> B[Leitores por layout]
    B --> C[Normalização conservadora]
    C --> D[Cadastro e status de qualidade]
  end
  subgraph Atendimento[Pipeline determinístico entregue]
    E[Pedidos CSV / Slack / EML] --> F[Interpretação de pistas]
    D --> G[Busca indexada]
    F --> G
    G --> H[Validação de identidade e política]
    H --> I{Decisão}
    I --> J[enviar — recomendação]
    I --> K[pedir_informacao]
    I --> L[escalar]
  end
  I --> M[200 exemplos rotulados]
  I --> N[7.800 predições sem gabarito]
  subgraph IA[Experimento isolado — 3 pedidos sintéticos]
    X[Groq / GPT-OSS 20B] --> Y[Validação de trechos]
    Y --> Z[Busca e regras locais simuladas]
  end
```

**Separação crítica:** o ramo de Groq é uma **demonstração experimental**, e **não** foi usado para gerar `results/predicoes.csv`. O LLM extrai pistas explícitas, mas não pode definir acesso, aprovar o pagamento, selecionar o comprovante a enviar ou contornar regras.

### Componentes e responsabilidades

| Componente | Código | Papel e saída |
|---|---|---|
| Diagnóstico de layout | `src/analise_inicial.py`, `src/analise_layouts.py` | Inventário, detecção de formatos e anomalias. |
| Leitura de dados legados | `src/leitor_xml.py`, `src/leitor_txt.py`, `src/leitor_excel.py` | Extração específica por formato, sem inferir valores financeiros. |
| Consolidação e normalização | `src/consolidar_base.py`, `src/normalizar_comprovantes.py` | Padronização, flags de qualidade, preservação de origem. |
| Cadastro e política | `src/cadastros_permissoes.py` | Centro de custo, área responsável, regra de folha, bloqueios. |
| Ingestão e interpretação de pedidos | `src/ler_pedidos.py`, `src/interpretar_pedidos.py` | Unificação e extração determinística de pistas. |
| Busca | `src/motor_busca.py` | Índices por protocolo, fornecedor, data/mês e valor exato; conflitos entre vias. |
| Decisão | `src/decidir_atendimento.py` | Aplica política, ambiguidade, restrições e redige resposta-modelo. |
| Avaliação e entrega | `src/avaliar_treino.py`, `src/gerar_predicoes.py` | Métricas dos 200 rotulados e exportação dos 7.800 sem gabarito. |
| IA experimental | `src/ia_semantica_groq.py`, `src/integrar_ia_demo.py` | LLM para pistas literais; validação e demo com dados sintéticos. |

## 3. Decisões e alternativas consideradas

| Decisão | Justificativa | Alternativa e motivo para não adotá-la na entrega |
|---|---|---|
| Python + `csv`, `json`, `xml` e `openpyxl` | Bibliotecas auditáveis; baixa complexidade de operação local. | Plataforma de ETL gerenciada: custo e infraestrutura desnecessários ao escopo do case. |
| Leitores por layout | Permitem lidar com XMLs malformados, 3 padrões TXT, encodings e abas variáveis. | Parser universal sem regras de qualidade: risco de interpretar incorretamente valores e datas. |
| Preservar registros antes de agrupar | Segunda via pode ser mesmo pagamento; conflito de CNPJ, valor, data, fornecedor ou CC não deve ser descartado. | Deduplicação simples por protocolo: poderia esconder divergências relevantes. |
| Busca estruturada | Determinística, explicável, testável e barata para pistas exatas. | LLM/embeddings como fonte final de verdade: aproximam candidatos, mas não comprovam identidade. |
| Autorização em código | Acesso é verificado após identificação do pagamento e comparação com a política. | Autorização pelo LLM: não oferece garantia de cumprimento de regras. |
| Groq `openai/gpt-oss-20b` para semântica | Permite testar interpretação de linguagem natural com contrato JSON e validação local. | LLM para decidir tudo: mais superfície de risco; não foi incorporado à baseline entregue. |
| Resposta rascunhada, sem envio | Garante que o case é reproduzível sem conectores de comunicação ou anexos reais. | Integração direta com Slack/e-mail/Drive: dependeria de autenticação, autorização e trilhas de auditoria de produção. |

### Regras concretas de correspondência

- Apenas **um pagamento lógico** com dados suficientes pode chegar à recomendação `enviar`; múltiplos pagamentos distintos resultam em pedido de esclarecimento.
- Vias de um mesmo protocolo são agrupadas **apenas para análise**. Diferenças entre campos financeiros ou **CNPJ** sinalizam conflito e impedem envio automático; o arquivo original é preservado para rastreabilidade.
- Valores aproximados **não são filtros de igualdade exata**. Após encontrar candidato único e verificar permissão, a versão atual aceita como evidência adicional diferença de até **5% do valor informado**, **somente** com protocolo informado ou com fornecedor reconhecido + data exata. É uma **heurística experimental**, não uma política da OLX, e deve ser calibrada em amostra independente antes de produção.
- A escolha de via privilegia segunda via mais recente se não houver conflito e se todos os requisitos de segurança forem cumpridos.

## 4. Política e Human-in-the-loop

| Situação | Ação no protótipo | Intervenção humana requerida |
|---|---|---|
| Candidato único, dados válidos, permissão confirmada | `enviar` (recomendação) | Em produção, conector autenticado e envio auditável. |
| Dois ou mais pagamentos possíveis | `pedir_informacao` | Solicitante complementa data/valor; se persistir, Financeiro analisa. |
| Falta de dados mínimos ou data insegura | `pedir_informacao` | Solicitante confirma informações. |
| Sem correspondência comprovável | `escalar` | Financeiro investiga outros sistemas/arquivos. |
| Área solicitante sem permissão / identidade não cadastrada | `escalar` | Financeiro valida identidade e acesso por canal confiável; **não** divulgar identificadores do pagamento. |
| Folha fora de RH/Finanças, CC divergente | `escalar` | RH/Finanças ou responsável por governança valida acesso. |
| Dados financeiros conflitantes, CNPJs divergentes ou cadastro bloqueado | `escalar` | Conciliação/correção humana antes de liberar. |

**Regra de segurança:** o motor não envia anexos e zera `Protocolo` e `Arquivo` na exportação de ações diferentes de `enviar`. Informações bancárias completas não entram nas respostas.

## 5. Riscos residuais e evolução para produção

1. **Identidade dos canais:** nos exports fictícios há IDs/e-mails, mas um cabeçalho `.eml` ou campo CSV não substitui OAuth/SSO e verificação do remetente em produção.
2. **Dados e privacidade:** armazenamento com criptografia, segregação, controle de acesso, retenção e rastreabilidade; revisão antes de transmitir textos à API externa.
3. **Validação independente:** o gabarito de 200 amostras foi usado no refinamento das regras; a acurácia de 89,5% **não** é uma estimativa cega de produção.
4. **Heurísticas:** tolerância de 5% e interpretação de datas parciais devem ser testadas em conjunto de validação separado; lidar explicitamente com ano em referências mensais.
5. **Operação:** idempotência, confirmação do envio, fila de exceções, métricas por regra, logs sem dados sensíveis, observabilidade, versionamento de política, revisão de vieses e tentativas de prompt injection.
6. **Camada semântica:** avaliar ganho incremental da Groq em conjunto rotulado separado, comparar custo/latência/falsos positivos e implantar gradualmente com fallback determinístico.

## 6. Evidência reproduzível

- Execução dos testes: `python -m unittest discover -s tests -p "test_*.py" -v` → **143 testes aprovados** na versão atual, incluindo 16 testes de leitura XML/TXT/Excel.
- Conjunto rotulado: **179/200 (89,5%)** nas decisões e correspondências; **0 recomendações `enviar` contra rótulos que exigiam outra ação**.
- Arquivo público: **7.800 linhas** em `results/predicoes.csv`, construídas pela baseline sem Groq.
- Não houve transmissão real de comprovantes nem avaliação dos 7.800 rótulos ocultos.

[← Voltar ao README](../README.md)
