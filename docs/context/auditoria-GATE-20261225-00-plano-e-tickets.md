# GATE-20261225-00 — Auditoria do produto: plano e tickets

**Decisões do dono:** produto para outras pessoas; código pode ir a modelos externos para melhorar a análise;
página oficial única da Mini App é o padrão, com opção de alterar ou hospedar a própria.
**Fora do escopo:** equipes e nuvem, reescrever a Mini App em framework, mais modelos na cadeia, dividir
`gatekeeper.py` antes da CI, mais chaves de configuração.

"Feito" quer dizer implementado e testado no repositório; nada aqui foi instalado ou testado ao vivo.

| Ticket | Estado | O que entrou / o que falta |
|---|---|---|
| A1 Lançamento | parcial | Teste de versão única. Falta: workflow por tag, enxugar o pacote npm |
| A2 Retenção | parcial | Backups (5), logs e telemetria com rodízio, sessão sem `.tmp`. Falta: limpeza diária de `runs/`, `.tmp` antigos, aviso no doctor |
| A3 Resistência | feito | Número inválido vira padrão; falha de carga pergunta; sem chave fixa de assinatura |
| A4 Privacidade | feito | Máscara em um só ponto, versão reduzida nunca vira completa, documentação do que sai |
| A5 Backend lento | aberto | |
| A6 CI | aberto | Instalar dependências, usar pytest (o `unittest` pula as funções soltas), compilar todos os hooks |
| A7 Estado por sessão e travas | aberto | |
| A8 Headless e governor | parcial | Governor não roda mais `claude update`. Falta: executor headless único, custo, `Retry-After` |
| A9 Endurecimento no código-fonte | aberto | Depois de A6 |
| A10 Plataformas | aberto | |
| Q1 Lançador npm | aberto | Repassar todos os comandos da CLI e `configure --set` |
| Q2 Decisão na Mini App | feito | Negar ao lado de Permitir, próxima pendência, avisos acima dos painéis |
| Q3 Predefinições do governor | feito | Gravam os limites de 5 h e semanal |
| Q4 Diagnóstico | feito | `decisions` sempre exibe, `explain` por modo, UTF-8, último evento de cada tipo |
| Q5 Lista e erros da Mini App | aberto | |
| Q6 Documentação e desinstalação | aberto | |
| Q7 Acessibilidade | feito | Contraste, foco, Esc, movimento reduzido, avisos anunciados |
| F1 Diferença no cartão | feito | Chat e Mini App, com cores e segredos mascarados |
| F2 Recibo de entrega | aberto | |
| F3 Decisões recentes e avaliação | aberto | |
| F4 Configuração guiada | aberto | |
| F5 Silêncio e resumo | aberto | |
| F6 Permissão por projeto | aberto | |

**Achado durante a execução:** o revisor do autônomo via só 1.200 caracteres de arquivo novo e negava pelo
próprio corte. Agora vê até 6.000 e, acima disso, o começo e o fim.
