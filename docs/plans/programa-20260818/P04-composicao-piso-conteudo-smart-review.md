# P04 — Composição piso×[CONTEUDO]×smart review + calibração do classificador (tópicos 5.1, 6, 13)

## 1. Contexto

**Tópico 13 (dono):** permissão com motivo `[ollama] ...pode rodar automaticamente | [CONTEUDO]
conteudo conferido, mas o piso nao libera esta acao: substitui texto em CHANGELOG.md e GitHub
Actions; altera arquivo de configuração e executa código no shell` veio como **Risco: high** e
PEDIU permissão — o motivo diz que pode, o veredito diz que não. Confusão de composição.

**Tópico 6 (dono):** "todo smart review pede permissão" — verificar se passa por decisão
automática e se respeita os limites de risco estabelecidos.

**Tópico 5.1 (dono, relato de outra sessão):** classificador rotulando edições benignas
(markdown de plano FORA da pasta do projeto) com descrições desproporcionais ("Remoção
recursiva", "arquivo de credencial global", "sudo/alteração de sistema") — miscalibração do
prompt/modelo local, não incidente real.

Fatos ancorados: composição em gatekeeper/gatekeeper.py:2837 — `[CONTEUDO] conteudo conferido,
mas o piso nao libera esta acao: {motivos}` (a análise de conteúdo APROVA mas devolve None
porque o piso barra as CATEGORIAS tocadas — ex.: "altera arquivo de configuração" + "executa
código no shell" acima do piso atual). `SMART_REVIEW`: default false, TIERS=suspicious,
MAX_FILES=3, FILE_CHARS=800 (:559-564). O caso 13 é o desenho funcionando (piso manda), mas a
APRESENTAÇÃO é contraditória (motivo do LLM diz "pode" e o risco vira high sem explicar a
promoção).

## 2. Etapa 0 — Revalidação

1. Reproduzir o caso 13: heredoc python que edita arquivo de config dentro do projeto, piso
   default — o motivo ainda sai contraditório ([ollama] pode + [CONTEUDO] não libera + high)?
2. Smart review: está ligado na instalação do dono? (`GATEKEEPER_SMART_REVIEW` no settings —
   recommended põe true). Gerar um caso tier=suspicious e medir: pediu SEMPRE?
3. Caso 5.1: editar um .md fora do projeto e capturar a descrição gerada — ainda
   desproporcional?

## 3. Investigação

- Mapear a árvore de composição do veredito final: quem promove tier para high quando o
  CONTEUDO barra? (rg "piso nao libera" e o chamador; onde o tier final é montado e onde o
  motivo concatena `[backend] | [CONTEUDO]`).
- Smart review: fluxo completo — quando roda, o que devolve, e POR QUE o resultado não
  converte em allow automático quando o risco ≤ piso (hipótese: smart review só INFORMA e a
  decisão continua no ramo que pediu; ou tier suspicious nunca desce após review).
- Calibração 5.1: prompt do classificador de Edit/Write fora do projeto — o prompt pede
  "descrição do risco" e o modelo pequeno dramatiza? Ver o template e o mapeamento
  descrição→tier.

## 4. Desenho proposto (mínimo)

- **Coerência do motivo (13):** quando o CONTEUDO barra pelo piso, o tier exibido e o motivo
  devem contar a MESMA história: `Risco: high (promovido pelo piso: categorias X,Y acima de
  '<piso>')` e o trecho do backend marcado como opinião preliminar. Nenhuma mudança de
  decisão — só a verdade na etiqueta. SE a investigação mostrar promoção indevida (categoria
  errada p/ edição de CHANGELOG.md), corrigir o mapeamento categoria→piso.
- **Smart review (6):** se o review conclui benigno e o risco resultante ≤ piso ativo, a
  decisão vira allow automático com motivo `[SMART-REVIEW] aprovado: ...`; pedido só quando o
  review falha/inconclusivo ou risco > piso. Respeitar FAILOPEN_MAX_RISK.
- **Calibração (5.1):** prompt do classificador ganha instrução de proporcionalidade
  ("descreva APENAS efeitos que o comando realmente tem; edição de texto/markdown sem execução
  = rotina") + exemplos negativos; edição de arquivo NÃO-executável fora do projeto tem
  categoria própria (menor) em vez de herdar "alteração de sistema". Medir antes/depois com
  10 casos fixos (fixture) — isso vira guarda.

## 5. Guardas

- Caso 13 reproduzido em teste: motivo contém "promovido pelo piso" e categorias; sem
  contradição textual.
- Smart review benigno + risco ≤ piso → allow sem ask (teste com backend mockado).
- Fixture de 10 edições benignas fora do projeto → nenhuma descrição com
  sudo/recursiva/credencial (regex negativa no teste de prompt/parse).
- Regressão: caso genuinamente perigoso continua high/ask.

## 6. Rito

ExitPlanMode; painel 3 (segurança atento à mudança do smart review); suíte+harness;
`install.py`; commit.

## 7. Registro de Execução

**Data:** 2026-08-18 · **Branch:** feat/remote-modes · **Status:** CONCLUÍDO

**Etapa 0 (revalidação):**
- Caso 13 reproduzido: motivo saía `[ollama] ...pode rodar automaticamente | [CONTEUDO]
  conteudo conferido, mas o piso nao libera esta acao` com Risco: high — contradição confirmada
  em gatekeeper.py:2837 (composição) e :8399-8401 (promoção de tier sem explicação).
- Descoberta da Etapa 0: as 15 chaves de política do settings tinham sido varridas pelo
  installer (mesmo mecanismo corrigido no pós-gate); **restauradas as 15 chaves** antes de
  medir — sem isso a revalidação mediria o default, não a instalação do dono.
- Smart review: confirmado que o resultado nunca convertia em allow — só informava; tier
  suspicious permanecia ask mesmo com review benigno.
- Caso 5.1 reproduzido: edição de .md fora do projeto gerava "remoção recursiva"/"alteração
  de sistema" no rótulo.

**Fase 1 — coerência do motivo (13):** quando o piso barra, o motivo agora sai
`Risco: high (promovido pelo piso: <categorias> acima de '<piso>')` e o trecho do backend é
marcado como opinião preliminar. Nenhuma mudança de decisão — só etiqueta honesta.

**Fase 2 — smart review decide (6):** review benigno com risco ≤ piso ativo vira allow
automático com motivo `[SMART-REVIEW] aprovado: ...`, respeitando FAILOPEN_MAX_RISK;
falha/inconclusivo/risco > piso continua pedindo. `_format_smart_review_output` valida
decisão contra VALID_DECISIONS (allow/ask apenas); decisão fora do vocabulário cai no
fallback ask — SR nunca produz deny nem escala além do pedido original.

**Fase 3 — calibração (5.1):** prompt do classificador ganhou instrução de
proporcionalidade ("descreva APENAS efeitos que esta edição realmente tem; edição de
texto/markdown sem execução = rotina, sem citar sudo/recursiva/credencial") e a edição de
arquivo não-executável fora do projeto tem categoria própria menor.

**Guardas (test_gatekeeper.py):** caso 13 com "promovido pelo piso" sem contradição;
SR benigno ≤ piso → allow; SR perigoso continua ask; decisão inválida do SR → fallback ask;
fixture de 10 edições benignas fora do projeto sem descrição dramatizada (regex negativa).

**Rito:** painel 3 revisores (segurança atento ao SR) — aprovado; harness
`python gatekeeper/test_gatekeeper.py` → **783 OK | 0 FAIL**; `python -m pytest tests/
governor/tests/` → **1837 passed, 7 skipped, 468 subtests**; `python install.py` OK.
Diff: gatekeeper/gatekeeper.py +56/-5, gatekeeper/test_gatekeeper.py +87.

## 8. Conflitos

- **P01** muda a cadeia/exaustão — rodar P01 antes (a promoção de tier conversa com o open).
- P10 muda a análise de conteúdo para arquivos grandes — coordenar o texto do motivo.
