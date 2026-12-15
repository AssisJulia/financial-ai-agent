# Next AI OLX — Agente de atendimento de comprovantes financeiros

> **Case técnico | Pipeline de dados, interpretação de solicitações, busca estruturada e autorização determinística**

## Resumo executivo

Este projeto aborda a triagem de solicitações internas de comprovantes de pagamento recebidas por **CSV, Slack e e-mail**. O objetivo é localizar o pagamento solicitado, conferir as regras de acesso e produzir uma das três ações previstas no exercício:

- **`enviar`** — há um pagamento inequivocamente identificado, com dados utilizáveis e solicitante autorizado;
- **`pedir_informacao`** — faltam dados para distinguir pagamentos ou há mais de uma possibilidade;
- **`escalar`** — não há comprovante correspondente, a pessoa não tem autorização ou existe impedimento que exige análise humana.

A solução separa **interpretação de linguagem natural** de **decisões críticas de segurança**. A integração real com o LLM da Groq é demonstrada em casos sintéticos, enquanto o arquivo `results/predicoes.csv` contém as **7.800 predições da linha de base determinística**. **A IA não foi utilizada para gerar essas 7.800 predições**, e não houve envio real de documentos.

## Resultados observados

| Indicador | Resultado | Escopo |
|---|---:|---|
| Arquivos de comprovantes | 175 | 100 XML, 50 TXT, 25 Excel |
| Registros extraídos | 149.834 | 49.984 XML + 49.842 TXT + 50.008 Excel |
| Pedidos ingeridos | 8.000 | 3.000 CSV + 3.000 Slack + 2.000 e-mails |
| Pagamentos lógicos indexados | 147.997 | Após agrupamento; não equivale a comprovantes sem restrição |
| Pagamentos lógicos com restrição | 6.882 | Diagnóstico do motor de busca |
| Acerto da **ação** no conjunto rotulado | **179/200 (89,5%)** | Treinamento; não é desempenho medido nos 7.800 ocultos |
| Falsos `enviar` identificados | **0** | Apenas nos 200 exemplos rotulados |
| Testes automatizados | **120/120** | Execução integral local |
| Predições exportadas | **7.800** | `results/predicoes.csv` |
| Teste com LLM real | 3/3 respostas validadas | Pedidos **sintéticos**; sem alteração das predições |

> **Interpretação dos resultados:** passar nos testes não garante ausência de falhas em produção. Os 200 exemplos foram usados para diagnóstico e avaliação do protótipo; o desempenho fora dessa amostra ainda é desconhecido.

## Arquitetura

```mermaid
flowchart TD
    A[100 XML + 50 TXT + 25 Excel] --> B[Leitores e diagnóstico de ingestão]
    B --> C[Consolidação e normalização]
    C --> D[Enriquecimento cadastral e qualidade]
    E[3.000 CSV + 3.000 Slack + 2.000 EML] --> F[Ingestão de pedidos]
    F --> G[Extração determinística de pistas]
    G --> H[Busca estruturada e agrupamento de vias]
    D --> H
    H --> I[Regras de autorização e decisão]
    J[Cadastro de solicitantes / CC / fornecedores] --> I
    I --> K[enviar / pedir_informacao / escalar]
    K --> L[predicoes.csv — baseline de 7.800 pedidos]
    F -. experimento separado .-> M[Groq: extração de pistas em dados sintéticos]
    M -. somente sugestões validadas .-> N[Demo integrada com busca e permissão fictícias]
    N -. sem alterar .-> L
```

**Princípios de projeto:**

1. **Segurança antes da automação:** as decisões de envio não são delegadas ao modelo de linguagem.
2. **Falha conservadora:** dados ausentes, suspeitos ou conflitantes impedem confirmação automática.
3. **Rastreabilidade:** preservação de origem, arquivo e registros para auditoria local.
4. **Human-in-the-loop:** solicitações não resolvidas são encaminhadas ou exigem informações adicionais.
5. **Custo controlado:** parsing e busca determinísticos; LLM apenas em tarefas de interpretação que justifiquem seu uso.

## Regras de negócio do exercício

A implementação considera a política fictícia fornecida no case:

| Regra | Tratamento |
|---|---|
| Folha de pagamento (`CC-RH-02`) | Acesso somente para **RH** e **Finanças**; demais áreas devem ser escaladas. |
| Área dona do centro de custo | O solicitante deve pertencer à área responsável; centro de custo ausente pode ser consultado no cadastro de fornecedor. |
| Mais de um pagamento possível | Pedir data ou valor; segunda via/cópia do **mesmo** pagamento não representa pagamento diferente. |
| Informações bancárias | Não exibir conta completa nem código de barras; no máximo os quatro últimos dígitos da conta. |
| Comprovante não encontrado | Escalar; não inventar correspondências. |
| Pedido incompleto | Solicitar as informações que faltam para identificar o pagamento. |

A identidade no exercício é consultada nos metadados simulados dos canais e no cadastro; **em produção, é obrigatório autenticar os conectores/identidades**, pois texto livre e cabeçalhos de e-mail não constituem prova suficiente.

## Organização do repositório

```text
.
├── src/
│   ├── analise_inicial.py            # Inventário inicial da base
│   ├── analise_layouts.py           # Diagnóstico de layouts
│   ├── leitor_xml.py                # Ingestão XML e recuperação de trechos íntegros
│   ├── leitor_txt.py                # Ingestão TXT (três layouts)
│   ├── leitor_excel.py              # Ingestão Excel (cabeçalhos variáveis)
│   ├── consolidar_base.py           # Consolidação bruta, sem deduplicação cega
│   ├── normalizar_comprovantes.py   # Datas, valores, protocolos e flags de qualidade
│   ├── cadastros_permissoes.py      # Cadastro, centro de custo e controle de acesso
│   ├── ler_pedidos.py               # CSV, JSON Slack e arquivos EML
│   ├── interpretar_pedidos.py       # Extração determinística de pistas
│   ├── motor_busca.py               # Índices, candidatos e vias
│   ├── decidir_atendimento.py       # Regras finais de decisão da baseline
│   ├── avaliar_treino.py           # Avaliação dos 200 exemplos rotulados
│   ├── analisar_divergencias_treino.py
│   ├── sugerir_fornecedores.py      # Similaridade textual exploratória
│   ├── validar_sugestoes.py         # Conferência conservadora das sugestões
│   ├── gerar_predicoes.py          # Exporta somente os 7.800 pedidos sem rótulo
│   ├── ia_semantica_groq.py         # Integração Groq: extração sem autorização
│   ├── ia_semantica.py              # Implementação experimental anterior
│   └── integrar_ia_demo.py         # Fluxo sintético IA + busca + permissões
├── tests/                            # Testes automatizados (unittest)
├── results/
│   └── predicoes.csv                # Entregável da baseline
├── data/
│   ├── input/                       # Não versionado
│   └── processed/                   # Não versionado
├── requirements.txt
└── README.md
```

As pastas `data/input/`, `data/processed/`, `.venv/` e credenciais são deliberadamente ignoradas pelo Git.

## Como executar localmente

### 1. Pré-requisitos

- Python **3.14** (versão utilizada no desenvolvimento: 3.14.3);
- Git;
- `openpyxl`, para ler os cadastros e comprovantes Excel;
- Windows PowerShell nos exemplos abaixo (os scripts Python são multiplataforma).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Disponibilizar a base do exercício

Extraia o ZIP **localmente** em `data/input/base_candidato/`, preservando `comprovantes/`, `pedidos/`, `treino/`, `centros_de_custo.xlsx` e os documentos Markdown. A base original **não é distribuída neste repositório**.

### 3. Construir a base de comprovantes

Execute na **raiz do repositório**, nesta ordem:

```powershell
.\.venv\Scripts\python.exe src\analise_inicial.py
.\.venv\Scripts\python.exe src\analise_layouts.py
.\.venv\Scripts\python.exe src\leitor_xml.py
.\.venv\Scripts\python.exe src\leitor_txt.py
.\.venv\Scripts\python.exe src\leitor_excel.py
.\.venv\Scripts\python.exe src\consolidar_base.py
.\.venv\Scripts\python.exe src\normalizar_comprovantes.py
.\.venv\Scripts\python.exe src\cadastros_permissoes.py
```

Os resultados intermediários são armazenados em `data/processed/`. Relatórios de diagnóstico individuais podem conter dados do exercício e permanecem **fora do Git**.

### 4. Processar pedidos, buscar e gerar decisões

```powershell
.\.venv\Scripts\python.exe src\ler_pedidos.py
.\.venv\Scripts\python.exe src\interpretar_pedidos.py
.\.venv\Scripts\python.exe src\motor_busca.py
.\.venv\Scripts\python.exe src\decidir_atendimento.py
.\.venv\Scripts\python.exe src\avaliar_treino.py
.\.venv\Scripts\python.exe src\gerar_predicoes.py
```

O arquivo final da **baseline** é `results/predicoes.csv`, com as colunas exigidas: `Id_pedido`, `acao`, `Protocolo`, `Arquivo`, `Justificativa`, `resposta_rascunho`.

### 5. Testes

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
```

Na última execução registrada: **120 testes, sem falhas**. Os testes unitários de LLM usam respostas simuladas, portanto não exigem chave de API.

### 6. Experimento opcional com IA real (Groq)

Apenas o **modo sintético `--demo`** foi validado. O modo real transfere texto de pedidos a um serviço externo e **não deve ser executado sem permissão explícita e análise de privacidade**.

Para testar a demo, crie uma chave no Groq Cloud e configure-a **somente na sessão atual** do PowerShell:

```powershell
$chave = Read-Host "Chave da Groq" -AsSecureString
$env:GROQ_API_KEY = ([System.Net.NetworkCredential]::new("", $chave).Password).Trim()
.\.venv\Scripts\python.exe src\ia_semantica_groq.py --demo
.\.venv\Scripts\python.exe src\integrar_ia_demo.py
```

- Modelo utilizado no teste: `openai/gpt-oss-20b`.
- Chamadas demonstradas: 3 solicitações sintéticas; **1.481 tokens de entrada e 1.199 tokens de saída**.
- Resultado da demo: **3 respostas aceitas para conferência**; o modelo errou a flag de ambiguidade em um exemplo, detectada por regra local.
- O modelo retorna **pistas textuais**, não autorizações, protocolo confirmado ou arquivo para envio.
- O uso gratuito depende dos limites e condições da Groq; para estimativas de produção, multiplicar tokens esperados por pedido pelas tarifas e limites vigentes no provedor. Não se pode assumir custo zero em escala.

## Avaliação e trade-offs

A **baseline determinística** obteve 179 acertos em 200 exemplos (89,5%). Os 21 casos divergentes foram investigados: 11 pedidos com nomes de fornecedores não reconhecidos e valores aproximados, nove pedidos com fornecedor não reconhecido e referência apenas ao mês, e um possível conflito entre vias. Essas categorias são **hipóteses de causa**, não erros definitivamente atribuídos ao modelo.

A etapa exploratória de similaridade encontrou sugestões fortes, mas **nenhuma delas foi promovida automaticamente a `enviar`**: um nome semelhante não comprova a identidade de um fornecedor ou de um pagamento. O uso de LLM em **dados reais do case** permanece experimental, não incorporado à baseline entregue.

**Escolhas e alternativas:**

| Escolha | Motivação | Limitação / alternativa |
|---|---|---|
| Parsers específicos por layout | Previsibilidade e auditabilidade | Mantê-los diante de mudanças de layout exige manutenção |
| Busca por campos e índices | Reduz custo e facilita explicações | Linguagem vaga exige desambiguação; embeddings/LLM são opções futuras |
| Agrupar vias, preservar conflitos | Evita contar segunda via como pagamento distinto | Conflitos relevantes bloqueiam automação |
| Política em código, fora do LLM | Evita que a IA conceda permissão | É necessário manter cadastros e autenticação confiáveis |
| Groq para extração semântica | Demonstra LLM real com custo inicial limitado | Validado em três exemplos sintéticos; requer avaliação adicional |

## Limitações conhecidas e próximos passos

- **Cobertura de ingestão:** 149.834 linhas extraídas não correspondem a 150.000 comprovantes perfeitos; há registros malformados, ausência de campos e oito linhas Excel acima da contagem de referência. Não houve deduplicação destrutiva.
- **Qualidade:** 4.532 registros requerem revisão após a normalização; há bloqueios adicionais de cadastro. Classificação `NORMALIZADO` não significa `AUTORIZADO`.
- **Matching:** pagamentos podem ser ambíguos; correspondência por similaridade não é identidade confirmada.
- **Segurança:** os identificadores dos exports são fictícios; uma implantação real exige autenticação do canal, revisão de acessos, armazenamento e auditoria apropriados.
- **Avaliação:** 89,5% é medição nos exemplos rotulados disponibilizados, **não** estimativa confiável de desempenho nos 7.800 sem rótulo. O LLM ainda não demonstrou melhora mensurada nessa baseline.
- **Entrega:** a ação `enviar` no CSV é uma **recomendação simulada**, e não uma transmissão de comprovante.

## Privacidade e publicação

O código e os testes podem ser publicados, mas as bases brutas, cadastros, solicitações individuais, relatórios detalhados, chaves de API e arquivos processados devem permanecer locais. Antes de tornar o repositório público, revisar `git status`, `git diff --cached --name-only` e o conteúdo de `results/predicoes.csv` conforme as condições do exercício.

**Recomendação para produção:** acrescentar auditoria por decisão, controle de versões das políticas, autenticação SSO e revisão humana para exceções; não confiar em campos declarados no corpo das mensagens.

---

**Escopo:** protótipo desenvolvido para um case fictício de avaliação técnica; não é um serviço financeiro em produção e não executa transferências nem envia comprovantes.
