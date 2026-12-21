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
