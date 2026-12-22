# IPTV-Stream-Lab — regras do projeto

Fonte única do catálogo de canais e do snapshot de lives que o Mosaico
TV lê (`reports/remote-catalog.json` e `reports/youtube-live-status.json`).
Este repo não é o app: ele resolve, a cada ciclo de ~5 minutos, qual é a
live atual de cada canal aprovado e publica o snapshot. O Mosaico guarda
o canal, não o link da live — quando um jornal acaba e outro começa, é
aqui que a troca acontece sem o usuário fazer nada.

## Regras firmadas pelo Helber

- Sempre o máximo, nunca o mínimo — aqui isso é confiabilidade: o
  catálogo nunca cai em silêncio e um canal confirmado não pode sumir
  no ciclo seguinte.
- Olhar minuciosamente tudo em volta do problema antes de corrigir;
  causa raiz com evidência antes da correção, e corrigir a classe do
  erro com teste de regressão, não só o sintoma.
- Nada pago: ferramentas e tiers gratuitos apenas; nunca vincular
  billing. Nunca expor tokens, chaves ou segredos em chat ou arquivos
  (o PAT do gatilho externo vive fora do repo).
- Comunicação em português (pt-BR).

## Sinal oficial, sempre

- Canal internacional só por sinal oficial: YouTube ou HLS da própria
  emissora. Restream pirata não entra, mesmo que funcione; diretório de
  terceiros com stream público não prova origem oficial.
- Exceção decidida por ele: CNN Portugal fica como está, sem reabrir.
  CNN Brasil entra pelo canal oficial do YouTube (a página ao vivo do
  site roda esse mesmo player; não há HLS oficial separado para trocar).
- Canal em trial só sai do trial com o veredito dele tocando na TV;
  silêncio não é confirmação nem recusa. Expansão de canais novos só
  depois da escolha dele (verificados+trial ou só verificados) — nada
  entra no catálogo antes.
- Gaules são canais distintos e nunca se espelham: "Gaules" e "Gaules 1"
  têm chave de cache própria e a live de um nunca resolve para o outro.

## Snapshot e cota: o que nunca pode quebrar

- Live conhecida nunca é apagada por erro ou cota: snapshot vazio ou
  velho não derruba catálogo nem live. O exportador só publica live com
  `verified_at` recente (≤1 h) e fallback HLS só quando a URL resolvida
  é válida (host do provedor, marcador de stream, token numérico);
  placeholder estático sem token nunca é publicável.
- Ciclo curto com dois gatilhos intercalados (GitHub Actions e
  cron-job.org, America/Sao_Paulo), um cobrindo a falha do outro.
  Revalidação barata primeiro; busca só quando o programa troca.
- A cota de busca é o gargalo: canal tocando tem reserva de busca para a
  troca de programa, e canal sem live conhecida tem teto próprio para
  não queimar a cota do dia e deixar a troca sem busca. Não afrouxar
  esses tetos sem refazer a conta da cota.
- Descoberta de live sem `video_id` conhecido lê primeiro a página
  pública `/live` do canal (sem cota de busca) e só publica o
  candidato depois de verificado pelo Data API (`videos.list` +
  elegibilidade); busca é reserva. Sondagem tem orçamento por ciclo
  e rotação pelo canal há mais tempo sem sondagem — ordem fixa de
  catálogo nunca pode deixar a cauda faminta (2026-12-21: os 89
  canais novos do Mundo 2 ficaram o dia todo em "aguardando live
  verificada" porque o teto de busca já tinha sido gasto pelos
  canais antigos aguardando). Conta vigente refeita nessa data:
  bucket de busca 100/dia, teto interno 85, aguardando 60, reserva
  de 25 para troca de programa. Canal aguardando que nunca foi
  sondado pela página `/live` (sem `last_discovery_at`) ignora o
  `next_check` legado da era da busca: em 2026-12-21 a correção da
  descoberta mergeou e publicou, mas o snapshot veio com zero lives
  do Mundo 2 porque os 89 canais estavam presos no retry horário
  antigo e a sondagem nunca rodou naquele ciclo.
- Elegibilidade de live NÃO exige `embeddable`: desde a beta135 o
  Mosaico toca YouTube pelo motor/página MeeTube, não pelo embed
  oficial. Em 2026-12-21 à noite, 45 dos 89 canais novos do Mundo 2
  nomeavam live na página `/live` e só 5 publicaram — a cauda sondada
  não rendia live verificada (BR 24/7 incluídos), a cabeça da fila
  queimou o teto diário de busca de aguardando e nenhum motivo era
  registrado. Regras que saíram daí: todo resultado `waiting` carrega
  `reason` legível no log do refresh (página sem live, candidato
  inelegível com o porquê, busca indisponível/nenhuma); candidato da
  página inelegível por região/título não gasta busca (redescobriria a
  mesma live); busca de aguardando tem pacing por ciclo além do teto
  diário, com rotação por última sondagem e última busca, pra cauda
  receber busca no mesmo dia; falha transitória (teto/pacing) retenta
  em minutos, não em uma hora. Restrição de região para BR continua
  valendo: live geo-bloqueada pro Brasil não toca na TV dele.
  Correção de elegibilidade também precisa destravar quem já esperava:
  entrada `waiting` sem `reason` é veredito anterior à correção (o
  campo chegou com ela) e ignora o `next_check` uma vez, no ritmo do
  orçamento do ciclo — em 2026-12-21 à noite o fix do embeddable
  mergeou 21:36Z e os snapshots de 21:37Z/21:48Z seguiram com só 5
  lives do Mundo 2 porque todos os aguardando já tinham sido sondados
  sob a elegibilidade antiga e dormiam atrás do gate horário.
- Alerta de snapshot velho: avisar uma vez por episódio se ficar vazio
  ou velho demais, conferindo direto antes de alertar.

## Publicação e validação

- Autorização permanente dele: merge e publicação por conta própria com
  CI verde, avisando o resultado; nunca publicar com CI vermelho e
  nunca pedir autorização de novo para o que já está autorizado.
- Este repo não tem CI de PR: validar com o `youtube-tests.yml` por
  dispatch na branch antes de mergear. Depois do merge, republicar o
  snapshot e conferir `reports/remote-catalog.json` e
  `reports/youtube-live-status.json` frescos, com a contagem de canais
  e lives esperada, antes de anunciar.
- A integração do GitHub não escreve nem dispara workflows: edição de
  workflow e dispatch são pelo navegador logado.
- Teste de contrato do catálogo compara com o publicado de verdade:
  diferença só é aceitável para fallback resolvido válido do mesmo
  canal; todo o resto é igualdade exata, inclusive a contagem de
  canais. Nunca regenerar o catálogo publicado offline se isso derruba
  sinal resolvido até o próximo ciclo.
- Sondagem `/live` é na página **mobile** (`m.youtube.com`, UA
  mobile) e só aceita âncora do vídeo principal da página
  (canonical/og watch, `currentVideoEndpoint`, `videoDetails`).
  A página desktop é uma watch page cheia de recomendações e a
  heurística antiga (videoId perto de `"isLive":true`) resolvia
  para a live de outro canal — em 2026-12-21 à noite Azteca
  Noticias caiu na live do El Tiempo e Multimedios na do Milenio,
  rejeitadas como `wrong_channel` depois de queimar a busca; no
  Actions foram 28 `page_none` + 12 `page_ineligible` em ~41
  sondados e só 2 lives novas do Mundo 2 (5→7), com 87 aguardando
  e 46 `probe_deferred`. Medido na VM nos 89 canais do Mundo 2:
  mobile nomeou candidata em 50, desktop em 46 (várias erradas);
  a página mobile tem metade do tamanho e canonicaliza para a
  watch URL exatamente quando o canal está ao vivo. Conta de cota
  refeita com esse log: bucket de 100 `search.list`/dia com reset
  à meia-noite do Pacífico (o contador de tentativas segue a data
  do Pacífico, não UTC — reset UTC autorizava até dois tetos
  internos num mesmo dia real de bucket), teto interno 90,
  aguardando 65, reserva de 25 para troca de programa; tentativas
  em 63 já tinham passado do teto antigo de aguardando (60) e a
  busca estava indisponível por desenho. `probe_deferred` retenta
  em 240s para entrar no ciclo seguinte (~5 min), não em 600s.

- Descoberta sem cota tem **duas rotas independentes** e sonda o
  backlog inteiro num ciclo só: página mobile `/live` primeiro e,
  quando ela não nomeia nada, os badges ao vivo do browse
  InnerTube do canal (candidatos verificados em lote pelo
  `videos.list`). Em 2026-12-21 à noite, mesmo com a página mobile
  (PR #21), o Mundo 2 ficou em 5–6 lives com 39 `probe_deferred`
  e +1 live por ciclo: o orçamento de 40 sondagens sequenciais
  rotacionava a cauda enquanto os sondados dormiam 600–3600s, e
  no Actions a página mobile devolvia `page_none` para canais que
  a sonda da VM resolvia (51/89 candidatos na VM; InnerTube
  nomeou 28/89, com lives simultâneas). Sondagem agora é paralela
  (8 por vez) para todo canal aguardando devido, teto 120/ciclo
  como guarda, e o motivo distingue parede de consentimento/bot
  (`page_consent`/`page_bot`/`page_http_*`) de canal sem live
  (`page_no_anchor+innertube_none`). RSS/uploads **não** é rota:
  medido na mesma noite, o feed do canal nomeava a live em curso
  em só 2 de 19 lives conhecidas — live em andamento só entra no
  feed depois que acaba.

- Auditoria dos 113 do Mundo 2 (2026-12-21 noite, snapshot 00:08Z):
  89 YouTube (27 ao vivo verificados, 62 aguardando) + 24 HLS.
  Dos 62 aguardando, sondagem VM mobile+InnerTube nomeou candidata
  em 28 e desktop em mais 4 — todas live agendada/encerrada na
  verificação, ou seja fora do ar de verdade naquela hora, não
  presas. HLS: 15/24 responderam playlist viva da VM; 9 trial geo
  (RTP×7, Porto Canal, TV Zimbo) sem playlist fora da origem —
  só o veredito na TV dele fecha. Descoberta ganhou a página
  desktop como terceira rota (só âncoras do vídeo principal) e o
  retry de aguardando caiu para 240s, para o início do programa
  entrar no ciclo seguinte (~5 min), não dois ciclos depois.
