# Relatório de qualidade de dados

> Next AI — Grupo OLX | Análise agregada da base fictícia, execução em 15/12/2026

## 1. Metodologia e integridade

Foram inspecionados **175 arquivos** de comprovantes (100 XML, 50 TXT e 25 Excel) e **8.000 solicitações** (3.000 CSV, 3.000 Slack e 2.000 e-mails). Os relatórios foram gerados pelo pipeline de ingestão, consolidação, normalização e cadastro. **A ausência de uma linha na contagem esperada não permite concluir qual registro faltou**; os números representam o que os leitores efetivamente conseguiram extrair.

Decisões para preservar a integridade: não inventar valores, datas, protocolos ou fornecedores; não deduplicar cegamente; marcar casos suspeitos; não converter `NORMALIZADO` em `AUTORIZADO`; manter arquivos originais e registros detalhados **fora do repositório público**.

## 2. Cobertura de leitura

| Fonte | Arquivos | Registros extraídos | Particularidades |
|---|---:|---:|---|
| XML | 100 | 49.984 | Dois layouts (`XML_V1`/`XML_V2`); 10 arquivos apresentaram problemas de estrutura. |
| TXT | 50 | 49.842 | 15 layouts com `|`, 20 com `;`, 15 de largura fixa; 42 UTF-8 e 8 Windows-1252. |
| Excel | 25 | 50.008 | Cabeçalhos/abas heterogêneos; 9 abas auxiliares ou não reconhecidas foram ignoradas; sem falha total de leitura. |
| **Total** | **175** | **149.834** | A referência do enunciado é aproximadamente 150 mil registros. |

**Ocorrências por formato:** os XMLs foram processados com recuperação conservadora de registros íntegros quando possível. Em TXT, **157 linhas foram rejeitadas** por estrutura inválida, **45 linhas de controle foram ignoradas** e **68 separadores extras foram corrigidos**. Em Excel, abas sem cabeçalho compatível foram ignoradas, não interpretadas por adivinhação.

## 3. Problemas encontrados e tratamento aplicado

**Contagens por campo são incidências, não grupos mutuamente exclusivos. Uma linha pode apresentar mais de uma anomalia.**

| Ocorrência detectada | Incidências | Tratamento no pipeline | Destino/risco |
|---|---:|---|---|
| Data ausente | 1.204 | Campo mantido em branco, aviso de qualidade. | Não inferir data; revisão/bloqueio quando impede correspondência. |
| Valor ausente | 1.146 | Não fabricar valor financeiro. | Sem liberação automática de registro incompleto. |
| Centro de custo ausente/pendente | 1.558 | Cruzamento conservador com cadastro de fornecedor, priorizando CNPJ único ou nome exato. | Se não houver vínculo confiável: pendência de cadastro. |
| Protocolo ausente | 886 | Mantido ausente; preservar identificador original. | Não inventar protocolo para autorizar envio. |
| Data de calendário inválida | 543 | Sinalização por validade de data. | Requer revisão; não usar como correspondência confiável. |
| CNPJ com formato inválido | 1.416 | Sinalização da inconsistência; sem inferência do número correto. | Rever identificação/cadastro se necessário. |
| Valor não positivo | 776 | Sinalização de qualidade. | Não liberar como pagamento regular automaticamente. |
| Mês de data desconhecido | 34 | Não presumir mês. | Revisão. |

Na consolidação bruta, **4.732 linhas** tinham ao menos um campo ausente; os campos ausentes acima não devem ser somados para calcular número de linhas afetadas.

## 4. Resultado da normalização e do cadastro

| Status da normalização | Registros | Interpretação |
|---|---:|---|
| `NORMALIZADO` | 143.791 | Campos processados, **não** significa comprovante autorizado. |
| `REVISAR` | 4.532 | Defeitos que impedem tratamento automático seguro. |
| `PENDENTE_CADASTRO` | 1.511 | Informações exigem conciliação de centro de custo/fornecedor. |
| **Total** | **149.834** | Classificações da etapa de normalização. |

Na etapa posterior de cadastro/permissões:

| Estado de cadastro | Registros |
|---|---:|
| `APTO_VERIFICAR_PERMISSAO` | 142.897 |
| `BLOQUEADO_CADASTRO` | 2.405 |
| `BLOQUEADO_QUALIDADE` | 4.532 |
| **Total** | **149.834** |

A resolução do centro de custo utilizou o campo do comprovante em **145.811** registros, fornecedor via **CNPJ em 1.521** e fornecedor por **nome exato em 14**. Não se usou similaridade de nome para conceder acesso. A validação efetiva da área ocorre **por pedido**, na etapa de decisão.

## 5. Repetições, vias e conflitos

- A consolidação bruta identificou **1.534 grupos de protocolos repetidos** (3.068 linhas). Após a normalização, o relatório registrou **1.837 grupos** (3.674 linhas). A diferença decorre da etapa de tratamento e das chaves analisadas, não representa necessariamente novos pagamentos.
- O motor indexou **147.997 pagamentos lógicos**, encontrou **36 grupos com dados conflitantes** e **6.882 pagamentos lógicos com restrição de qualidade ou cadastro**.
- A lógica diferencia **duas vias do mesmo pagamento** de **dois pagamentos distintos**, e não suprime inconsistências de fornecedor, CNPJ, data, valor ou centro de custo.

**Política de tratamento:** se houver conflito em campos essenciais de registros agrupados, o sistema sinaliza o pagamento para **análise humana**, e não escolhe arbitrariamente uma versão.

## 6. Pedidos: completude e limites de interpretação

Foram unidos **8.000 IDs únicos**; não foram detectados campos de estrutura obrigatória ausentes no processo de leitura dos pedidos. Ainda assim, **texto incompleto** é frequente e não se confunde com ausência de coluna. Na interpretação:

| Característica das solicitações | Casos |
|---|---:|
| Fornecedor reconhecido exatamente | 6.689 |
| Fornecedor não reconhecido | 1.311 |
| Data exata identificada | 2.572 |
| Apenas mês | 1.955 |
| Mês e ano sem dia | 245 |
| Valor exato | 5.100 |
| Valor aproximado | 500 |
| Valor ausente | 2.400 |
| Pedidos de folha | 500 |

Ações preventivas: texto vago conduz a `pedir_informacao`; pagamento não localizado ou dados/permissões bloqueados conduzem a `escalar`; valores aproximados **nunca** são tratados como igualdade exata na busca.

## 7. Rastreamento de defeitos e descarte

| Tipo | Corrigido sem alterar o fato financeiro | Sinalizado | Ignorado/rejeitado |
|---|---|---|---|
| Separador TXT extra | 68 ajustes de parsing | — | — |
| TXT inconsistente | — | Diagnóstico por estrutura | 157 linhas rejeitadas |
| Linhas TXT de controle | — | — | 45 linhas fora do conjunto de pagamentos |
| Aba Excel incompatível | — | Motivo da incompatibilidade | 9 abas ignoradas |
| XML malformado | Fragmentos íntegros recuperados conforme parser | 10 arquivos com erro | Fragmentos irrecuperáveis não viram registros fictícios |
| Campos financeiros ausentes/errados | Normalização de formato quando inequívoca | `REVISAR` ou pendência | Valor financeiro não é inferido |
| Protocolos repetidos | Não deduplicados destrutivamente | Conflitos marcados | Nenhuma via excluída arbitrariamente |

## 8. Riscos, confidencialidade e evidências

Este relatório contém apenas **estatísticas agregadas**. Os arquivos de origem, solicitantes, comprovantes normalizados, exemplos individuais, gabarito e relatórios com amostras pertencem à pasta privada `data/` e não são publicados. Os JSONs de diagnóstico gerados em `results/` devem ser revisados antes de publicação porque alguns podem conter nomes de arquivos ou exemplos individualizados.

**Limitação:** a qualidade descrita é a da base fictícia do case. As regras de tratamento foram projetadas para minimizar riscos, mas devem ser testadas contra amostra externa em produção.

**Reprodução:** executar sequencialmente `src/analise_layouts.py`, leitores XML/TXT/Excel, `src/consolidar_base.py`, `src/normalizar_comprovantes.py`, `src/cadastros_permissoes.py`, `src/ler_pedidos.py` e `src/interpretar_pedidos.py`, conforme o [README](../README.md).
