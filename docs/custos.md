# Estimativa de custo e viabilidade operacional

> Next AI — Grupo OLX | Valores referenciais em USD, consulta à documentação oficial da Groq em 15/12/2026.

## 1. Separação: custo observado x equivalente teórico

| Categoria | Situação | Como interpretar |
|---|---|---|
| Python, bibliotecas padrão e `openpyxl` | Sem cobrança por chamada de API no processamento local. | **Não é custo operacional zero**: máquina, energia e horas de desenvolvimento não foram mensuradas. |
| Groq `openai/gpt-oss-20b` — 3 pedidos sintéticos | Consumo relatado: **1.481 tokens de entrada + 1.199 tokens de saída**. | Consumo **registrado no experimento**, não custo faturado. |
| **Cobrança efetivamente paga à Groq** | **Não verificada** no painel/fatura da conta. | Não afirmar R$ 0,00 ou US$ 0,00 como gasto real sem conferência. |
| ChatGPT usado no desenvolvimento | Não atribuída despesa marginal especificamente ao projeto. | Um plano pessoal existente, se aplicável, não deve ser confundido com preço de API. |

## 2. Modelo de cálculo de API

Na consulta de **15/12/2026**, a documentação oficial da Groq indicava para `openai/gpt-oss-20b` (preço público por **1 milhão** de tokens):

| Tipo | Tarifa referencial |
|---|---:|
| Entrada (input) | **US$ 0,17 / 1M tokens** |
| Saída (output) | **US$ 0,36 / 1M tokens** |

Fonte oficial (reconfirmar antes da banca): https://console.groq.com/docs/model/openai/gpt-oss-20b

**Fórmula:** `custo_USD = (tokens_entrada × 0,17 + tokens_saida × 0,36) / 1.000.000`.

**Equivalente de preço de tabela para o experimento** (não necessariamente valor cobrado):

- Entrada: `1.481 × 0,17 / 1.000.000 = US$ 0,00025177`.
- Saída: `1.199 × 0,36 / 1.000.000 = US$ 0,00043164`.
- **Total teórico das três chamadas: US$ 0,00068341**, arredondado: **US$ 0,00068**.
- Média por solicitação na amostra: **US$ 0,00022780**, aproximadamente **494 tokens de entrada e 400 de saída**.


### Atualização do experimento

A demonstração sintética foi executada novamente em 15/12/2026.

| Execução | Entrada | Saída | Custo teórico |
|---|---:|---:|---:|
| Primeira | 1.481 | 1.199 | US$ 0,00068341 |
| Segunda | 1.481 | 1.341 | US$ 0,00073453 |
| **Total** | **2.962** | **2.540** | **US$ 0,00141794** |

Valores calculados com as tarifas referenciais anteriores.
A cobrança efetiva da conta não foi verificada.
As projeções abaixo utilizam a média da primeira execução.

## 3. Projeção de produção — somente inferência LLM

O cálculo abaixo **extrapola a média dos três exemplos sintéticos**. O custo real poderá ser maior por textos longos, prompts alterados, reprocessamentos, chamadas adicionais, respostas maiores, retries e mudanças de tarifa. Os números **não representam cotação contratual**.

| Pedidos/mês | Proporção que usa Groq | Chamadas estimadas | Custo mensal referencial (USD) |
|---:|---:|---:|---:|
| 8.000 | 20% (triagem seletiva) | 1.600 | **US$ 0,36** |
| 8.000 | 100% | 8.000 | **US$ 1,82** |
| 50.000 | 100% | 50.000 | **US$ 11,39** |
| 100.000 | 100% | 100.000 | **US$ 22,78** |

> Esses valores se referem **exclusivamente à inferência de texto** e podem ser irrelevantes perante infraestrutura, integração, tratamento de exceções e auditoria. Nenhuma das 7.800 predições públicas consumiu Groq; elas foram geradas pelo pipeline determinístico.

## 4. Estrutura de custo completa para produção

| Categoria | No protótipo | Em produção |
|---|---|---|
| IA generativa | Demo de três pedidos | Volume de tokens, retries, reserva de capacidade, limites por minuto. |
| Processamento e armazenamento | Ambiente local | Execução agendada, banco/indexação, backup, retenção e criptografia. |
| Integração | Leitura de arquivos, nenhum envio | Conectores autenticados de Slack, e-mail e repositório, filas e webhooks. |
| Segurança e conformidade | Políticas em código e arquivos privados | SSO/RBAC, gestão de segredos, logs, DLP, conformidade e revisão de acesso. |
| Operação humana | Decisão de `escalar` simulada | Tempo de analistas para casos não localizados, ambíguos ou bloqueados. |
| Engenharia | Não medido | Suporte, observabilidade, manutenção de layouts e evolução de políticas. |

## 5. Otimizações sugeridas

1. **Camada determinística primeiro:** chamar IA apenas quando a interpretação textual falhar ou houver ambiguidade que o modelo possa realmente ajudar a esclarecer.
2. **Prompts enxutos:** enviar somente texto minimamente necessário, sem cadastros completos, anexos ou dados bancários; validação local obrigatória.
3. **Tabelas de índice e cache seguro:** evitar pesquisa repetitiva e chamadas desnecessárias; não armazenar material sensível sem governança.
4. **Controle de orçamento:** alertas de consumo, limites de requisições e monitoramento de tokens de entrada/saída.
5. **Testes A/B e revisão humana:** só ampliar a IA se reduzir retrabalho sem aumentar recomendações inseguras.

## 6. Projeção de impacto no negócio — hipótese, não resultado medido

Como simulação de ordem de grandeza, **se** 8.000 pedidos fossem recebidos por mês, **se** 20% pudessem ser resolvidos sem atendimento manual e **se** cada um poupasse **5 minutos de trabalho humano**, a economia bruta seria `8.000 × 20% × 5 ÷ 60 ≈ 133 horas/mês`.

Esse cálculo **não descreve resultado efetivamente obtido pelo protótipo**, não considera tempo de conferência/revisão e não mede taxa de automação real. Antes de usar no business case, a OLX precisaria medir tempo médio de atendimento atual, percentual de casos elegíveis, taxa de retrabalho, custo-hora e esforço de implantação.

[← Voltar ao README](../README.md)
