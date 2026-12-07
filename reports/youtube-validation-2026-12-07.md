# Validação das 10 emissoras — 2026-12-07

Relatório da etapa 4 (backend) da tarefa "Concluir notícias internacionais no
Mosaico TV". Método: revisão pública (busca na web + páginas oficiais) em
2026-12-07. **Nenhum canal foi aprovado**: a validação completa exige ainda
(1) a chamada oficial à YouTube Data API v3 (confirma o mapeamento
channel_id → canal, `status.embeddable`, `privacyStatus` e restrição de
região para BR) e (2) o teste manual de playback no Brasil
(`br_playback_review.py`). Ambas dependem do workflow
"YouTube live validation" com o secret `YOUTUBE_API_KEY`, que **não foi
possível disparar nem confirmar** nesta etapa (ver "Secret" abaixo).

## Secret YOUTUBE_API_KEY — NÃO CONFIRMADO

- Histórico público de Actions em 2026-12-07: só há execuções de
  "YouTube recovery tests" (4x) e "IPTV validation" (3x). Nenhuma execução de
  "YouTube live validation", "Export reviewed YouTube live snapshot" ou
  "YouTube daily monitoring" — ou seja, nenhum workflow que usa o secret
  jamais rodou (com sucesso ou falha). Não há evidência verificável por
  leitura de que o secret exista ou funcione.
- O valor do secret nunca pode ser lido; a confirmação só é possível
  observando uma execução do workflow "YouTube live validation" passar do
  passo "Check API configuration".

## O que foi verificado por emissora

Legenda: **Identidade** = o canal do YouTube é o oficial da emissora
(evidência pública). **Ao vivo** = há transmissão ao vivo recente/regular.
**ID confirmado** = o `channel_id` do `channels.json` foi confirmado por uma
URL pública independente (nem todo canal teve essa confirmação — nesses
casos vale apenas o `identity_verified: true` pré-existente no repo, que
não foi revalidado aqui). **API** = `channels.list` + `search` + `videos.list`
via workflow (pendente). **BR playback** = teste manual no Brasil (pendente).

| Emissora | Identidade | Ao vivo | ID confirmado | API | BR playback | Aprovada? |
|---|---|---|---|---|---|---|
| TN (AR) | sim — canal "Todo Noticias" (@todonoticias), site tn.com.ar | sim — "TN EN VIVO" 24h; Skywall 100% (12/10–02/12/2026) | não | pendente | pendente | **não** |
| C5N (AR) | sim — vídeos do canal linkam @c5n/live e c5n.com | sim — "24-hour live stream"; Skywall 99% | não | pendente | pendente | **não** |
| A24 (AR) | sim — canal A24com, 2,6 mi inscritos, site a24.com | sim — "A24 EN VIVO" no ar desde 19/06/2025; Skywall 95% | sim (c/A24com/live) | pendente | pendente | **não** |
| LN+ (AR) | sim — "LN+, el canal de televisión de LA NACION", 24h no YouTube | sim — transmissão contínua 24h; Skywall sem dado | não | pendente | pendente | **não** |
| Crónica TV (AR) | sim — canal "Crónica TV" | sim — "CRÓNICA EN VIVO LAS 24 HORAS"; Skywall 95% | sim (UCT7KFGv6s2a-rh2Jq8ZdM1g) | pendente | pendente | **não** |
| 24 Horas TVN (CL) | sim — canal "24 Horas - TVN Chile", 2 mi inscritos | sim — lives diárias "24 Horas Al Día" 02–06/12/2026; 30/30 dias no ar, 702h (livedatastream) | não | pendente | pendente | **não** |
| CNN Chile (CL) | sim — canal @cnnchile, 1,1 mi inscritos, site cnnchile.com | parcial — lives por programa (ex.: "CNN AM" 19/11/2026), não 24/7 contínuo | não | pendente | pendente | **não** |
| T13 (CL) | sim — canal "Teletrece" @T13_cl, 3,08 mi inscritos, site t13.cl | sim — "T13 EN VIVO"; lives diárias | sim (UCsRnhjcUCR78Q3Ud6OXCTNg) | pendente | pendente | **não** |
| CHV Noticias (CL) | sim — canal CHV Noticias, site chvnoticias.cl | sim — "CHV Noticias 24/7 - Señal Internacional" + centrais diárias 02–06/12/2026; Skywall 95% | não | pendente | pendente | **não** |
| Meganoticias Ahora (CL) | sim — canal "MEGA Oficial" (10,4 mi inscritos); Megamedia: 24/7 via YouTube | sim — "EN VIVO | Meganoticias Ahora" diário 01–06/12/2026 | não | pendente | pendente | **não** |

## Ressalvas por emissora (o que a API precisa desempatar)

- **TN, C5N, LN+, 24 Horas TVN, CNN Chile, CHV Noticias, Meganoticias
  Ahora**: o `channel_id` do `channels.json` não foi confirmado por URL
  pública independente nesta passada. A confirmação autoritativa é o
  `channels.list` do workflow de validação (título do canal para aquele ID).
- **LN+**: os vídeos de LN+ aparecem publicados no canal de La Nación; é
  preciso confirmar via API se `UCba3hpU7EFBSk817y9qZkiA` é o canal de LN+
  ou o canal principal de La Nación.
- **Meganoticias Ahora**: os lives aparecem no canal "MEGA Oficial"; o
  `channels.json` registra handle `Meganoticiasoficial` e
  `programming_reference` https://www.youtube.com/watch?v=CGWWwKIqjpM.
  Confirmar via API se `UCkccyEbqhhM3uKOI6Shm-4Q` é o canal correto.
- **24 Horas TVN e CNN Chile**: lives por noticiário/programa, não um único
  stream contínuo. O resolver precisa encontrar o live corrente via `search`
  a cada verificação; para 24 Horas TVN não há `preferred_live_title`
  configurado (T13 tem: "EN VIVO: Noticias de Chile y el mundo").
- **CNN Chile**: entre noticiários pode não haver live ativo — o snapshot
  pode ficar legitimamente vazio nesses intervalos (estado `waiting`, não
  erro).
- **T13**: a membresia paga 13i é separada; o live gratuito "T13 EN VIVO"
  existe e é o que o app deve usar.
- **24 Horas TVN e CHV Noticias**: o `external_monitor.status: blocked`
  (07/12/2026, Free-TV) refere-se às fontes HLS, não ao YouTube — não
  afeta a validação do YouTube.

## Próximos passos para aprovar (nada disso foi feito aqui)

1. Disparar manualmente o workflow **"YouTube live validation"**
   (`.github/workflows/youtube-live.yml`, `workflow_dispatch`) — exige o
   secret `YOUTUBE_API_KEY` configurado. Ele roda `validate_youtube.py` +
   `br_playback_review.py` e publica o artefato `youtube-validation`.
2. Com o artefato em mãos, conferir por emissora: título do canal confere
   com a emissora, `resolution.state` em (`playing`, `switch`) com
   `video_id`, `embeddable: true`, público e sem bloqueio para BR.
3. Fazer o teste manual de playback no Brasil (sem VPN, sem login,
   embedado) e preencher `reports/br-playback-review.json`.
4. Só então preencher em `channels.json`, por emissora aprovada:
   `youtube.official_review_status: "approved"` e
   `youtube.br_playback_verified: true` — e rodar `export_catalog.py` +
   `export_live_status.py` para refletir no catálogo e no snapshot.
5. Publicar o snapshot em URL estável com o workflow preparado em
   `publish-live-snapshot.yml` (a aplicar via navegador; ver relatório da
   etapa 4 ao coordenador).

## Fontes

- Buscas na web em 2026-12-07 (canais oficiais no YouTube, sites oficiais
  das emissoras, Skywall `live-on-youtube` CC BY 4.0, livedatastream).
- `channels.json` e `reports/remote-catalog.json` do repositório (estado em
  2026-12-07, commit `fed5527`).
- Histórico público de Actions: https://github.com/helbermoura2/IPTV-Stream-Lab/actions
  (só "YouTube recovery tests" e "IPTV validation" executados até aqui).
