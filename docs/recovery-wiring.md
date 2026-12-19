# Ligando a recuperação automática (`RecoveryController.on_ended`) à produção

## O problema

`RecoveryController` (`recovery_controller.py`) é uma biblioteca Python
server-side: `on_ended(country, name, video_id)` exclui o vídeo encerrado,
revalida o canal no cache central (`LiveCache.refresh` com `ended_video`) e
devolve a próxima instrução via `select_playback`. Nada em produção a
invoca, e o app Mosaico TV (Android) não pode importar código Python nem
receber a `YOUTUBE_API_KEY` — portanto **não há como o app chamar
`on_ended` diretamente**. A recuperação precisa acontecer em dois lugares:

## 1. Lado do app (a implementar na frente do app)

Quando o player do YouTube sinalizar fim de vídeo (`onEnded` / erro de
reprodução), o app deve executar o equivalente cliente-side de
`on_ended`, sem chave de API:

1. Buscar o snapshot publicado em URL estável
   (`reports/youtube-live-status.json`, ver workflow
   `publish-live-snapshot.yml`): se a entrada do canal trouxer um
   `video_id` diferente do encerrado e com `verified_at` recente
   (≤ 1 h), tocar o novo `video_id`.
2. Senão, abrir o `youtube_live_url` da entrada (a página `/live` do
   canal oficial no YouTube), que resolve para o live corrente do canal.
3. Se nem o snapshot nem o `/live` resolverem, mostrar estado de espera
   e tentar de novo em 60 s (`playback_policy.retry_seconds`), sem
   tocar HLS não aprovado.

Isso reproduz o comportamento de `RecoveryController.instruction`:
excluir o vídeo encerrado, preferir o live verificado corrente e, na
falta dele, esperar — nunca tocar fonte não aprovada.

## 2. Lado do backend (feito nesta etapa)

- O snapshot passa a incluir `youtube_live_url` por entrada
  (`export_live_status.py`), que é o fallback do passo 2 acima.
- O cache central (`youtube_cache.py` + `youtube_resolver.py`) conta
  **só chamadas de busca** no limite diário interno de 70 (o balde
  próprio do `search.list` é de 100 chamadas/dia), e não cada refresh.
  Revalidar um vídeo conhecido usa `videos.list` (1 unidade do balde
  separado de 10.000/dia). O ciclo de publicação é de **10 minutos**:
  quem está tocando é revalidado a cada ciclo (18 canais aprovados ×
  144 ciclos = 2.592 unidades/dia no pior caso), então o fim de um
  jornal é detectado em até ~10 minutos e a busca da live nova acontece
  na mesma rodada. Canal sem live conhecida só busca até 40 buscas/dia;
  as 30 restantes ficam reservadas para troca de programa de canal que
  estava tocando, para canal em espera permanente não queimar o
  orçamento cedo e deixar a troca sem busca (falha de 2026-12-12).
  `resolve(..., allow_search=False)` pula a busca e devolve `waiting`
  quando o orçamento acabou, sem apagar live conhecida.
- `refresh_approved_lives.py` continua sendo o único caminho server-side
  que chama `on_ended`-like (`LiveCache.refresh` com `ended_video`) com
  a chave — via workflow agendado, não no app.

## O que NÃO fazer

- Não embutir `YOUTUBE_API_KEY` no APK nem chamar a YouTube Data API
  direto do app: a cota diária (70 buscas) é compartilhada e o snapshot
  de 10 minutos já cobre a revalidação.
- Não usar os HLS de `channels.json` como fallback automático: todos
  estão `authorized: false` / `review: pending` e o `playback_policy`
  só aceita fontes aprovadas.
- Não tratar `youtube_live_url` como prova de live ativo: ele é um
  atalho para a página do canal; a prova continua sendo o `video_id`
  com `verified_at` recente no snapshot.

