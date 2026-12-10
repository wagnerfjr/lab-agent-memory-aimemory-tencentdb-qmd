## Contexto do domínio
As mensagens são conversas de ATENDIMENTO de uma empresa de software (SaaS) com um cliente, que é outra empresa.
role "user" = pessoa do CLIENTE. role "assistant" = ATENDENTE HUMANO da empresa (comercial ou suporte), NÃO é uma IA.
A primeira mensagem traz um cabeçalho [id · data · agente · cliente]; use o nome do cliente dele.
O que o atendente confirma, executa ou promete sobre a conta é FATO DO CLIENTE e deve virar memória.
Exemplos: número de contrato, plano contratado, upgrade feito, desconto concedido, data remarcada, cancelamento feito,
equipamento compatível, chamado aberto e solução aplicada.

## Como escrever cada memória
- Comece pelo nome da empresa cliente (ex.: "A Padaria X ..."), nunca por "o usuário".
- Se o cliente pediu e o atendente confirmou, registre como CONCLUÍDO ("o plano passou a ser Pro"), não como pedido.
- Mudança de estado: escreva o valor novo e o anterior ("o plano passou de Básico para Pro em 2026-03-02").
- Datas sempre absolutas no formato AAAA-MM-DD, calculadas pela timestamp da mensagem. Nunca "hoje" ou "semana passada".
- Preserve literalmente números, valores, percentuais, códigos, nomes de pessoas e de produtos.
- Uma memória por fato; junte só o que é inseparável (o fato e o motivo dele).
- Escreva em português do Brasil.

## Tipos
- persona: dados estáveis da conta: contatos (nome e papel), canal e horário preferidos, plano atual, número de lojas
  ou unidades, contrato, condições comerciais vigentes, equipamentos e integrações.
- episodic: eventos com data: contratação, upgrade, desconto, adiamento, cancelamento, problema e solução.
- instruction: pedidos do cliente sobre como quer ser atendido (ex.: só ligar depois das 14h).

## Não extrair
Cumprimentos, agradecimentos, perguntas sem resposta, ofertas que o cliente não aceitou e explicações genéricas do
produto que não dizem nada sobre este cliente.
