# Validação do Painel de Prevenção de Perdas

Execução em Windows, 30/11/2026. Planilhas de origem somente lidas, sem macros, atualização de consultas ou gravação.

## Arquivos reais processados

| Grupo | Linhas válidas | Arquivo / aba |
|---|---:|---|
| DLG0406119W – Auditoria | 261 | Pasta2.xlsx / DLG0406119W |
| DLG0406120W – Detalhe Auditoria | 266 | Pasta2.xlsx / DLG0406120W |
| DLG0406132W – Conferente | 136 | Pasta2.xlsx / DLG0406132W |
| DLG0406107W – Separador | 2760 | Pasta2.xlsx / DLG0406107W |
| HashData – coleta de auditoria | 64 | Analise de Produtividade.xlsb / Macro Auditoria |
| HashData – histórico da aba Base | 1818 | Analise de Produtividade.xlsb / Base |
| HashData – divergências | 366 | Anomalias de Expedição.xlsm / Anomalias Auditorias |
| Aderência HashData – coleta | 40 | Controle Testes Realizado.xlsm / Base HASHDATA |
| Aderência HashData – resultado | 445 | Controle Testes Realizado.xlsm / BD TESTE DE ADERÊNCIA |
| Pré-frio | 599 | PRÉ FRIO.xlsx / Plan1 |
| Devolução – LFTG0171 | 9563 | Analise de Devolução.xlsx / LFTG0171 |
| Devolução – anomalias físicas | 5768 | Analise de Devolução.xlsx / Anomalias Devolução |
| Devolução – LEMG0148 | 5170 | Analise de Devolução.xlsx / LEMG0148 |
| Amostragem – HashData | 2 | Analise de Variancia.xlsx / HashData |
| Cadastro de itens e embalagens | 648 | Analise de Variancia.xlsx / Base Item |
| Cadastro de itens e embalagens | 2 | Analise de Variancia.xlsx / Base Itens Exceção |
| Faturamento | 4129 | Fechamento Prevenção de Perdas CDMI Itajaí.xlsb / Faturamento |
| Fechamento – Base para conciliação | 5357 | Fechamento Prevenção de Perdas CDMI Itajaí.xlsb / Base |
| Custos com vigência explícita | 7526 | Analise de Produtividade.xlsb / Base Custo; somente colunas com datas de 2025 |

## Auditoria WYMS

Os 261 IDs de auditoria são únicos. Vincularam-se 266 detalhes e 136 registros de conferente pelo identificador. Os 2.760 registros de separador vincularam-se por carga e OE/viagem com um único candidato no universo recebido. A coluna DLG0406107W contém status, não ID de auditoria. OE/VIAGEM permanece separado de OE e viagem. Conferentes e separadores não multiplicam as 261 auditorias.

## Conciliação de abril de 2026

Faturamento por data original, sem filtros adicionais: app e leitura independente conferem 978 OEs e 4.490.696,23 kg. O indicador antigo salva 972 cargas em Dinamica!A3. A Base usa Data Ajustada e desloca os registros noturnos; o aplicativo usa a data original. Não se devem comparar os dois números com calendários diferentes.

Dinamica!B3 = 152,00069119905723; D3 = 10,000044575003688; E3 = 93,42105322277264%. A conta 1 − D3/B3 reproduz o valor salvo. Na cópia histórica XLSX, a fórmula explícita de E3 é 1-D3/B3. As frações auxiliares de contagem do legado não representam frações de auditoria.

No aplicativo: 176 eventos HashData em 157 OEs, contra 152 OEs com marcador no fechamento. Há 19 eventos adicionais em OEs que tiveram mais de uma auditoria. Há 6 OEs somente no aplicativo e 1 somente no fechamento, considerando os calendários acima. As OEs e linhas de origem estão em CONCILIACAO_2026-04.csv.

As fontes são fotografias distintas: Macro Auditoria preserva as coletas com ID e Base traz histórico já tratado. A contagem de eventos preserva auditorias distintas numa mesma carga. A sobreposição entre a coleta e o histórico é removida por OE/data; esse vínculo é conservador e deve ser revisado quando uma carga for reauditada em dias distintos. A acuracidade operacional permanece pendente até validar o mesmo universo de contagem e os erros de sobra.

## Prevenção, aderência e amostragem

Anomalias Auditorias!N2 calcula quantidade × peso médio do cadastro. O2 calcula custo × peso com fallback peso × 10 em caso de erro. Esse fallback é uma estimativa, separado e fora do valor confirmado. A Base do fechamento possui o filtro Analise de R$ = OK; o resumo de contenção mostra FALTA e SOBRA e PROCESSO = SEPARADOR. Ainda falta confirmar a regra que gera OK no XLSB e a elegibilidade de cada tipo/status. Por isso a prevenção confirmada não é ativada automaticamente.

Custos de colunas explicitamente datadas foram normalizados por mês de 2025. Colunas genéricas como Colunas7 e valores médios não foram atribuídos a 2026. Fica pendente o cadastro válido para o período das divergências. Nenhum custo foi inventado.

Aderência: 40 linhas de coleta geraram 37 IDs únicos; 445 linhas de controle tiveram 36 vínculos únicos com a coleta recebida. Os demais resultados ficam sem vínculo, pois o controle cobre mais datas que a coleta disponível. O campo de teste da exportação WYMS é preservado na origem e não cria testes no fluxo HashData. Meta histórica 15 preservada, periodicidade a confirmar.

Amostragem: as duas coletas são preservadas pelo ID. Pares balança/etiqueta válidos são comparados. Quando a etiqueta está ausente, usa-se a referência bruta do cadastro. A fórmula de caixa líquida do legado (Amostras!BN9) subtrai embalagens primária + secundária; o app reproduz essa subtração quando o cadastro item/SIF é inequívoco. A referência líquida vem de Média Liquido. O legado faz buscas pelo produto e pode reutilizar a primeira coleta; o app preserva cada coleta. As fórmulas de unidade e a busca peculiar de CZ9 ficam para validação específica se esse indicador for necessário.

Pré-frio: medição ausente permanece sem status, acima de 0 °C fica FORA DA META e 0 ou abaixo fica OK. O limite é editável. A fonte possui fórmulas sem cache em STATUS; o app registra a pendência original e calcula o status pela temperatura.

Devolução: NF de devolução, NF de referência, filial, item e placa ficam separados. Vínculos ambíguos não recebem o primeiro resultado. Diferença física = peso recebido na anomalia vinculada − peso da nota. Os valores de devolução e de teste não compõem a prevenção.

## Testes e limites

27 testes automatizados passaram: todos os grupos, reimportação, substituição e rollback, quatro telas WYMS com vários itens/responsáveis, NFs por carga, granularidade do faturamento, cobertura no mesmo universo/período, equivalências entre sistemas, ausência de bases, custos e fallback, aderência, pré-frio, amostragem e devolução. Os testes sintéticos usam banco temporário e não entram no painel de produção.

As nove telas passaram por execução em Streamlit AppTest. A visão geral foi inspecionada no navegador. Foi ajustado o texto das métricas para quebrar linha em telas estreitas. A conferência direta no Excel foi interrompida pelo usuário com Esc, e o controle nativo foi encerrado. O teste de abertura pelo .bat é registrado ao final deste relatório.

Leitura de XLSB usou os valores salvos pelo Excel. A extração de fórmulas binárias e filtros completos das tabelas dinâmicas do XLSB não foi possível pelo leitor. A leitura nativa pelo Excel falhou com erro de sessão de logon 0x80070520. A fórmula de acuracidade foi conferida na cópia histórica XLSX e contra o resultado salvo atual. Não se declara equivalência integral com todos os filtros do XLSB. As regras pendentes permanecem explícitas.


## Teste de abertura no Windows

ABRIR_PAINEL.bat foi executado na pasta Automação CD Itajai, com espaços e acentos no caminho. Na primeira execução criou .venv, instalou as dependências e respondeu à verificação de saúde em http://127.0.0.1:8501. Na segunda execução reutilizou o ambiente, sem reinstalação, e, com 8501 ocupada pelo teste, iniciou em http://127.0.0.1:8502. Ambos os servidores de teste foram encerrados automaticamente. Os testes de bootstrap usaram -SmokeTest, que suprime a abertura do navegador. Na utilização normal, o código chama a abertura do navegador depois da verificação de saúde; essa chamada não foi exercitada pelo modo de teste.

As 40 dependências diretas e transitivas do ambiente final foram fixadas em requirements-lock.txt. O ambiente final foi testado com Python 3.12 no Windows.

## Testes complementares com fontes reais

22 formulários da aba Macro erros foram normalizados em 30 linhas de produtos, preservando o ID e o bloco de origem, sem somá-los às divergências já tratadas na produção. Também foi validado o layout real de Faturamento da produtividade: 5.257 linhas, com OE em Numero OE. Esses testes complementam os fluxos reais importados na tabela acima. As equivalências entre sistemas, custos conflitantes/ausentes, bases ausentes, reimportação, substituição, rollback e combinações artificiais de múltiplos responsáveis foram exercitados com dados sintéticos isolados.
