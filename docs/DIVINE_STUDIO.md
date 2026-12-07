# Divine Studio

Ferramenta de edição de vídeo da Divine Medical Spa. Transforma os brutos em 3 versões prontas para postar, aplicando sozinha a marca, o template suave/glamour, o rodízio de fontes e SFX, a trilha original e o revisor de compliance.

## Mais rápido, com a mesma qualidade (07/12/2026)

Pedido do Renato: o app entregar o resultado mais rápido, sem perder qualidade. Medido num servidor de 4 núcleos com
um bruto falado de 40 s (um vídeo de teste, difícil de comprimir), o código de antes e o de agora na mesma máquina,
um depois do outro. No Mac os tempos são outros (lá a final sai pelo codificador de hardware), então o ganho pode
ser maior ou menor que o da tabela:

| O que você espera | Antes | Agora |
|---|---|---|
| Edição automática completa, do bruto até as 4 prévias para assistir | 220 s | 59 s |
| As 4 prévias de novo, depois de um ajuste | 199 s | 45 s |
| Exportar a final de uma versão que cabe no limite de tamanho | 139 s | 42 s |
| Exportar a final de uma versão que passa do limite (ajuste em 2 passes) | 176 s | 72 s |

A qualidade foi medida junto, comparando a final com os quadros compostos sem compressão (PSNR, quanto maior, mais
fiel): a final que cabe no limite foi de 47,59 dB para 50,49 dB; a que passa do limite, com o mesmo tamanho de
arquivo (28,3 MB), de 47,01 dB para 48,85 dB. Ficou mais rápido e um pouco mais fiel, porque a imagem passa por menos
compressões no caminho. Em troca, os arquivos guardam mais detalhe e saem um pouco maiores: no teste, a prévia foi de
13 MB para 15 MB e a final que cabe no limite, de 33 MB para 36 MB.

O que mudou por dentro (tudo com interruptor em `config/exportacao.yaml`):

- **Uma codificação só** (`direto:`): a final e a prévia são gravadas direto dos quadros compostos, sem o arquivo
  intermediário (master) que antes era gravado e depois lido de novo. A qualidade da final é a mesma regra de sempre
  (H.264 High, preset slow, crf 17, cor bt709, +faststart); só o caminho ficou mais curto, com uma geração de
  compressão a menos. O limite de tamanho (`limite_mb`, 30 MB) segue a regra de sempre: a final é gravada na
  qualidade cheia e, só se passar do limite, o tamanho é ajustado em 2 passes (`final_no_limite: dois_passes`). O 2º
  passe também sai direto dos quadros: a primeira gravação já guarda a análise do codificador (sem mudar o arquivo
  nem o tempo) e o app compõe os quadros de novo para gravar no tamanho exato, em vez de recodificar o arquivo
  pronto. É a melhor imagem que cabe no limite. A prévia leva o limite embutido na taxa e sai sempre numa passada
  só. Quem quiser a final também numa passada só pode pôr `final_no_limite: teto` (no teste, 40 s em vez de 72 s): em
  vídeo de dificuldade uniforme a imagem empata com a dos 2 passes; em vídeo com trechos calmos e agitados, os
  agitados perdem um pouco. A final em HEVC do modo alta qualidade continua pelo master, em 2 passes. Para voltar ao
  caminho antigo: `direto: {ligado: false}`.
- **Contas pesadas do quadro mais rápidas** (`acelerar:`, `divine_studio/acelera.py`): câmera, zoom, desfoque,
  misturas e cor passam pelo OpenCV quando ele está instalado (entrou no `requirements.txt`; no Mac o app instala
  sozinho ao atualizar). Sem ele o app usa Pillow e numpy, como sempre, e a imagem sai igual: os testes comparam os
  dois caminhos em cada conta (1 a 4 níveis de cor de diferença, em 255). Como a versão do OpenCV do Mac pode ser
  outra, o app prova o acelerador sozinho a cada uso (cada conta num quadro pequeno, comparada com o Pillow, em 2
  milésimos de segundo): se der erro ou imagem diferente, o OpenCV fica de fora, sai um aviso no log e a edição segue
  pelo Pillow. Para desligar: `acelerar: nao` ou a variável `DIVINE_SEM_OPENCV=1`. Com o OpenCV a prévia mostra a
  câmera com a mesma perspectiva da final (antes a prévia usava um atalho sem a inclinação).
- **Cor do vídeo feita no app** (`direto: yuv`): com o OpenCV, cada quadro já vai ao FFmpeg no formato do vídeo
  (YUV 4:2:0 bt709; na prévia, já em 720 de largura). Antes de usar esse caminho o app prova, uma vez, que a cor sai
  igual à do FFmpeg (blocos de cor conhecida, diferença de até 2 níveis); se a prova falhar, vale o caminho de sempre
  e aparece um aviso no log. Para desligar: `yuv: nao` ou `DIVINE_SEM_YUV=1`.
- **Textos e selos em inteiros**: as camadas de desenho fixo (texto, selo, degradê) são misturadas com tabelas
  prontas, só onde aparecem e só enquanto estão no ar (`divine_studio/compositor.py`).
- **O laço não espera** (`laco:`): uma thread adianta a leitura dos quadros da base e outra entrega os quadros
  prontos ao FFmpeg, enquanto o laço compõe o seguinte.
- **Base mais leve** (`base:`): o `trabalho/base.mov` (o bruto já cortado e tratado) é gravado numa codificação bem
  leve, em menos da metade do tempo, e é lido mais rápido em cada render. Em troca esse arquivo de trabalho fica cerca
  de 2 vezes maior (ele não é o vídeo que vai para a rede).
- **Cada versão começa mais cedo**: o movimento da imagem é medido uma vez por base e guardado ao lado dela
  (`base_movimento.json`); a medida de volume da mixagem fica guardada ao lado do WAV (`*_volume.json`), então a
  final depois da prévia não mede de novo; a sombra dos textos borra um canal em vez de quatro (mesma imagem); as
  regras em YAML são lidas pelo leitor em C.
- **Versões juntas** (`paralelo:`): até 4 versões ao mesmo tempo, uma por núcleo, com limite pela memória (1,6 GB por
  versão dentro de 60% da memória do computador: Mac de 8 GB faz 3 juntas, de 16 GB faz as 4).
- **Folha de contato** (`trabalho/V1_quadros.jpg`): sai dos quadros do próprio laço, sem abrir o vídeo pronto.

O que não mudou: a etapa de transcrição da fala e as regras de qualidade da final. O master antigo de uma versão
(`trabalho/V1_master.mov`) é apagado quando ela é renderizada de novo pelo caminho direto, porque não é mais usado.
No Mac a final continua saindo pelo codificador de hardware quando o FFmpeg tem; esse caminho não pôde ser medido
no servidor, por isso existem a prova de cor e as reservas (hardware que falha refaz no libx264; cor rápida que
falha refaz com a cor pelo FFmpeg).

Testes: `tests/test_acelera.py` (as contas nos dois caminhos), `tests/test_direto.py` (gravação direta, prova de cor,
limite de tamanho e reservas), `tests/test_arranque.py` (camadas, fundo do fechamento, medidas guardadas) e
`tests/test_desempenho.py` (versões juntas). Regra para o futuro: toda aceleração nova entra com um teste que compara
a imagem com o caminho de reserva e com um interruptor no YAML.

## Nível Edits e CapCut: design, fluxo, edição e imagens (06/12/2026)

Quinze frentes (dez, depois mais três e no fim mais duas) trabalharam em paralelo para o Divine Studio chegar ao nível do Edits e do CapCut: visual de app
profissional, um caminho só do bruto ao post, corte, legenda e áudio automáticos de editor, linha do tempo com atalhos
e desfazer, editor de fotos, exportação mais rápida e o app aprendendo com o que você muda à mão.

- **Visual Liquid Glass no painel**: fundo preto profundo com brilho dourado suave, cartões de vidro com aro duplo e
  botões em três níveis (dourado para a ação principal, vidro para as secundárias e link discreto). Foco pelo teclado
  visível, avisos e janelas de vidro com desfoque e barras de progresso de ouro líquido. No iPhone, a barra de baixo
  marca o item ativo com uma pílula dourada, os toques têm no mínimo 44 px e o conteúdo respeita o entalhe e a barra
  de início. Quem pede menos movimento no sistema vê o painel sem animações. As fontes da marca (Poppins, Lora e
  Cormorant Garamond) vêm de `Biblioteca_Fontes/ttf` pelo endereço `/fontes.css`, que só lista as que existem; sem a
  pasta, o painel usa a fonte do sistema. Os tokens de design (cores, espaçamentos, raios, sombras, letras e tempos de
  animação) ficam no `:root` de `divine_studio/web/estilo.css`; para telas novas há `.esqueleto` (carregando),
  `.estado-vazio`, `.giro-ouro` e `.botao-discreto`.
- **Um caminho só, do bruto ao post**: o cartão do topo do projeto mostra uma ação por vez. Sem vídeo, "⬆ Escolher o
  vídeo"; com vídeo, "✦ Criar edição" (na primeira vez não pergunta nada); editando, a etapa em palavras ("Ouvindo a
  sua fala", "Gerando as versões: 2 de 4 prontas"), a barra com a porcentagem real e quanto falta, com aviso quando
  está levando mais que o normal; prontas, as versões lado a lado, cada uma com "✓ Aprovar esta" logo abaixo do vídeo
  (no iPhone, deslize com o dedo); com a final pronta, "🚀 Postar" copia a legenda e abre o vídeo (folha de
  compartilhar no iPhone, download no Mac), e depois "✓ Já postei". Do vídeo no projeto até postado eram 6 toques e
  2 ou 3 janelas de confirmação; agora são 4 toques (a leitura da fala exigida pelo compliance continua). Se algo
  parar, o cartão diz em português simples o que aconteceu e o que fazer, com "↻ Tentar de novo" e "Ver detalhes".
  Nada sumiu: o resto fica em "⋯ Mais", no cartão e no topo do projeto. No Estúdio do computador, a aba "Aprovar e
  postar" abre sozinha quando há algo a fazer. Código em `web/fluxo.js` e `fluxo.css` (estados em
  `desenharProximoPasso`, no `app.js`).
- **Corte automático de editor**: o silêncio longo sai, mas cada fala fica com respiro natural antes (0,2 s) e depois
  (0,3 s), e nenhum corte cai no meio de uma palavra. Muletas esticadas ("ahn", "éé", "hummm") e gaguejos ("eu eu
  acho", "o laser o laser", "co- colágeno") saem sem deixar buraco. Errou e repetiu a frase: fica só a última tomada
  boa; se a nova foi largada no meio, fica a anterior, que estava completa. Ênfase ("muito muito", "já já") e frases
  parecidas de propósito ficam. Nos 3 primeiros segundos o hook entra direto: a primeira palavra começa logo após o
  corte e o começo segue o som da voz, para não comer a primeira sílaba. O resumo do que saiu (pausas, muletas,
  gaguejos e tomadas, em segundos) fica no topo de `trabalho/cortes.md`. Saiu algo bom: `manter_trechos: ["frase
  exata"]` no projeto.yaml; ficou algo ruim: `remover_trechos`. Regras em `config/edicao.yaml > corte` (as antigas de
  `preferencias.yaml > corte` continuam valendo por cima). No Vídeo Épico, a transição com whoosh entra só na troca de
  tomada; o corte de muleta ou gaguejo no meio da frase fica seco (`config/viral.yaml > modos.epico.nos_cortes_minimo_s`).
- **↩ Devolver o que o corte tirou (como no CapCut)**: depois de uma prévia com corte limpo, o projeto mostra, logo
  abaixo do próximo passo, o cartão "✂ O corte tirou N trechos com fala" (no Estúdio, na aba "Aprovar e postar").
  Toque para ver cada frase que saiu (tomadas repetidas e gaguejos longos) com o motivo e o momento no bruto. Saiu algo
  bom? Toque em "↩ Devolver": a frase exata entra em `manter_trechos` do projeto.yaml, o botão vira "✓ Vai voltar" e o
  trecho volta na próxima prévia. Tocar duas vezes não duplica nada. Pausas e muletas soltas não entram na lista. A
  lista vem de `trabalho/cortes.json`, gravado junto com o `cortes.md`; o que entra nela (motivos e mínimo de
  palavras) fica em `config/edicao.yaml > corte > devolver`. Código em `divine_studio/devolver.py` e `web/devolver.js`.
- **Legendas da fala de nível CapCut** (`legendas: true`): saem da tela "né", "ahn", "éé", o "tipo" de enrolação e as
  repetições gaguejadas, sem mexer no áudio. Nomes da marca e das tecnologias saem sempre escritos certo (Divine,
  Endolaser, CO2, HIPRO, CMSlim, Bumbum Up, Dr. Daniel Mendes, Av. Paulista...) e nada é acrescentado ao que foi
  falado. No máximo 2 linhas equilibradas, com o limite de letras medido na fonte e na largura da tela; a linha de cima
  não termina em "de" ou "que", e nome, número e unidade nunca se separam ("30 minutos", "Dr. Daniel"). Cada bloco fica
  o tempo de ler (17 letras por segundo) e blocos colados emendam sem a placa piscar. No Glass Glow, a palavra falada
  acende e uma PALAVRA-CHAVE dourada por bloco aparece em Poppins Bold caixa alta, com entrada sutil (`entrada.tipo`:
  subir, fade ou nenhuma). A legenda fica sempre fora das zonas mortas do Reels, e a faixa Legendas do Estúdio mostra
  os mesmos blocos do vídeo. Regras e dicionário em `config/legenda.yaml > fala`: para acrescentar um nome, escreva a
  grafia certa e os jeitos que a transcrição costuma escrever.
- **Áudio profissional automático**: o app faz sozinho o que o "Melhorar voz", o "Reduzir ruído" e o volume automático
  do CapCut e do Edits fazem, sem botão. Mede o ruído nas pausas do próprio vídeo e calibra a redução por ele, nivela a
  fala antes da mixagem, passa a voz pelo de-esser, pelo compressor suave e pela presença, e abaixa a trilha sozinha
  enquanto a pessoa fala (ela volta nas pausas, sem bombear). A mixagem fica sempre abaixo de -1 dBFS e a exportação
  sai em 2 passes no volume certo: -14 LUFS para Reels, Stories e Feed e -16 LUFS para a TV, com pico de no máximo
  -1 dBTP. Começo e fim do vídeo, SFX e gravações de dublagem entram e saem sem estalo. Regras em `config/audio.yaml`;
  alvos de LUFS em `config/exportacao.yaml`; volume da trilha em `config/preferencias.yaml > trilha`. Filtro que faltar
  no FFmpeg do Mac é pulado sem derrubar a edição.
- **Linha do tempo de editor profissional**: na aba Ajustar e no Estúdio, tudo o que você muda na linha do tempo e no
  inspetor pode ser desfeito com ⌘Z e refeito com ⇧⌘Z, ou pelos botões ↶ ↷ ao lado do zoom (também no iPhone).
  Atalhos: espaço toca e pausa; J, K e L voltam, pausam e avançam (de novo para 2x e 4x); ← → andam um quadro (com
  Shift, 1 s); ↑ ↓ pulam para o corte, a marca ou a palavra vizinha; I e O mudam o começo e o fim do item escolhido
  (sem item, marcam um trecho que o espaço toca sozinho); S divide o clipe; Delete apaga; Esc tira a seleção; + e −
  aproximam e afastam; \ cabe o vídeo inteiro; N liga e desliga o ímã; ? mostra a lista. Nenhuma tecla age com o
  cursor num campo de texto. Zoom também por ⌘ e a roda do mouse, pela pinça no trackpad e no iPhone e pelo controle
  deslizante. O ímã (🧲) gruda o que você arrasta na agulha, nos cortes, nas bordas dos outros efeitos e no começo e
  fim de cada palavra. A faixa Áudio mostra a forma de onda depois da primeira prévia (rota `/api/picos`,
  `divine_studio/timeline.py`, cache em `trabalho/picos_*.json`). Efeitos e clipes escolhidos ganham bordas douradas:
  arraste a borda para aparar. ⌘S com a linha do tempo na tela salva uma vez só. Regras em
  `config/estudio.yaml > linha_do_tempo`.
- **Editar foto** (botão no menu, no Mac e no iPhone): solte uma foto do Mac ou do iPhone, ou escolha uma do acervo,
  e ela vira Feed 4:5, Stories 9:16, Quadrado e Capa do Reels de uma vez. Arraste a foto para enquadrar cada formato e
  use o zoom; "◎ Ponto de foco" (toque no rosto) centraliza todos. Exposição, contraste, saturação, temperatura,
  nitidez e vinheta aparecem ao vivo e saem iguais no arquivo final; "✦ Auto" acerta luz e contraste sem mudar a cor
  natural. O texto Liquid Glass (frase, PALAVRA-CHAVE dourada e fecho em itálico) vai num cartão de vidro escuro ou
  claro, embaixo, no meio ou no alto, e passa pelo revisor de compliance; o logo Divine discreto pode ser desligado.
  Na Capa do Reels a tela marca as zonas mortas e a área que aparece na grade do perfil (3:4). "Ver como sai" mostra o
  arquivo final e "Exportar todos os formatos" grava os JPG em `entregas/AAAA-MM/Fotos`. Foto marcada como antes e
  depois (ou com "antes" e "depois" no nome) não sai para postar. Regras em `config/imagem.yaml`; código em
  `divine_studio/imagem.py`, `web/imagem.js` e `web/imagem.css`; fotos e edições em `projetos/.imagens/`, fora do Git.
- **Exportação mais rápida e pronta para o Instagram**: a final sai em H.264 High, yuv420p, 1080x1920 a 30 fps
  constantes, com a cor marcada em bt709 (o dourado da marca sai exato nos players) e o índice no começo do arquivo
  (+faststart). No Mac, o app usa o codificador de hardware (`h264_videotoolbox`) quando o FFmpeg tem, numa taxa de
  qualidade equivalente e nunca acima do `limite_mb`; se ele falhar, refaz sozinho no libx264 e avisa no log (para
  desligar: `video.hardware: nao` em `config/exportacao.yaml`). A prévia (`editar --rapido`) sai em 720 de largura com
  presets leves, com menos da metade do trabalho de exportação e arquivo menor (regras em `previa:`); a final não
  muda. As camadas de texto só são misturadas onde aparecem (mesmo resultado, pixel a pixel). As 3 versões renderizam
  em paralelo também na final, com limite pelos núcleos e pela memória (`paralelo:`, uma versão por núcleo e até 4
  juntas; ver "Mais rápido, com a mesma qualidade" no começo deste guia). O
  progresso real de cada versão aparece no log como `progresso V1: 42%`, e a tarefa do painel traz a `porcentagem`.
- **O app aprende com o que você muda à mão**: quando a edição automática termina, o app guarda o plano que montou
  (`trabalho/plano_auto.yaml`). Quando você aprova, exporta a final ou marca como agendado ou postado, ele compara esse
  plano com o projeto final e anota o que você mudou: altura e tamanho da legenda, efeitos tirados ou trocados (por
  tipo), hook da versão 1, volume da trilha, ritmo, efeitos automáticos, trilha e sons ligados ou não, e fontes da
  versão 1. Uma vez só fica anotada; a mesma mudança em 2 vídeos diferentes (`vira_padrao_em` em
  `config/aprende_edicoes.yaml`) vira padrão, aparece em "★ O que já aprendi com você" com o botão Esquecer, e a
  próxima edição automática já sai assim. As Sugestões do projeto mostram o que já virou padrão e o que falta repetir
  ("faltando mais 1 vídeo vira padrão"). Aprovar de novo o mesmo vídeo não conta duas vezes, final barrada pelo revisor
  de compliance não ensina nada e padrão esquecido só volta com mais 2 vídeos novos. Anotações em
  `projetos/.edicoes_observadas.json` (só no Mac); padrões no mesmo `projetos/.padroes_aprendidos.json` dos pedidos.
  Código em `divine_studio/aprende_edicoes.py`.
- **Painel testado de ponta a ponta e defeitos corrigidos**: "Criar projeto" de uma sugestão em Ideias e IA e o "Novo
  vídeo" voltaram a funcionar (davam erro 500). Aprovar um storyboard que ainda não foi gerado responde "gere o
  storyboard primeiro" e não exporta a final às cegas. Fora da linha do tempo, o ⌘S só grava o texto do projeto.yaml
  quando ele foi mexido (antes, gravava por cima do que os botões tinham acabado de ajustar). Arquivo novo do visual
  (CSS, JS, imagens e fontes) colocado direto em `divine_studio/web/` e ligado no `index.html` é servido sozinho, sem
  lista fixa no `painel.py`. `python3 -m pytest -q tests/test_e2e_painel.py` sobe o painel numa porta livre com um
  projeto sintético, percorre as rotas das telas, abre o projeto, toca o bruto, salva, cria projeto, solta um bruto,
  roda uma tarefa e o Parar, e confere que toda rota `/api` chamada pelas telas existe, sem tocar a pasta `projetos/`
  de verdade. Sem FFmpeg, os testes que precisam do vídeo pulam com o motivo.
- **Painel inteiro conferido no Mac e no iPhone**: no iPhone, desfazer, refazer, zoom e ímã da linha do tempo ficam
  numa linha só embaixo do play, e abas, menu "⋯ Mais", ideia e pedidos, Salvar e "Instalar a transcrição" têm 44 px
  de altura; o "⋯ Mais" do projeto abre inteiro na tela. No Estúdio do computador (tela de até 1560 px), a aba
  "Aprovar e postar" ocupa a coluna inteira do inspetor; enquanto há versões com "✓ Aprovar esta", a caixa de ideia e
  pedidos sai dessa aba para as versões caberem e volta nas outras abas e antes da edição. Se uma fonte de uma
  combinação não estiver no Mac, a tela de fontes mostra a amostra numa fonte que existe, com o aviso "Fonte X não
  instalada neste computador", em vez de erro (abrir o app ou `bash Biblioteca_Fontes/baixar_fontes.sh` baixa as que
  faltam). Com Mais ferramentas ligado, o botão Modo simples fica sempre à vista na ponta direita do menu.
- **Zona morta do Reels num lugar só**: topo, base e lateral direita dos botões do Reels ficam em
  `config/identidade.yaml > reels.zona_morta`, em px no quadro 1080x1920 (topo 250, base 380, direita 140). A legenda
  da fala usa o maior valor entre esses números, `config/legenda.yaml > fala.zona_morta_reels` e
  `config/marca.yaml > area_segura`. Se o Instagram mudar, muda ali. Os padrões de "O que já aprendi com você" valem
  mais que o valor que a edição automática põe sozinha, mas nunca religam um recurso desligado no projeto. Para testar
  sem modelo de transcrição, `DIVINE_TRANSCRICAO_TESTE=<arquivo .json de palavras>` conta como motor (no Mac a variável
  não existe e nada muda).
- **Toque e visibilidade**: no iPhone os pontos "!" da linha do tempo respondem a um toque de 44 px, e a faixa de
  ferramentas (Dividir, Efeitos...) mostra um degradê na borda direita quando há mais botões para deslizar. No Mac,
  com "Mais ferramentas" ligado, o Atualizar aparece só como ⟳ e fica sempre à vista na borda direita do menu, ao
  lado do Modo simples.
- **O que o app está aprendendo**: no cartão Ideia e pedidos, embaixo de "★ O que já aprendi com você", cada mudança
  que você fez à mão em 1 vídeo aparece numa linha discreta: "Aprendendo: ... (falta mais 1 vídeo)". Quando você
  fizer a mesma mudança em outro vídeo, ela vira padrão e ganha o botão Esquecer.
- **Testado aqui, confira no Mac**: tudo foi testado com vídeos sintéticos, no navegador do servidor e no iPhone
  emulado. Na primeira edição real, confira a voz (áudio novo), a legenda e o tempo da exportação no Mac.

## Pedidos precisos e o que o app aprende com você (21/11/2026)

- **Vários pedidos de uma vez, como você fala**: "aos 10 segundos tira o efeito e aos 12 troca o texto por Pele firme"
  vira dois pedidos, mesmo ditado sem pontuação. Número por extenso vale ("aos dez segundos").
- **"Mude, troque, melhore"**: "aos 10 segundos teve um elemento, mude" troca o efeito daquele ponto por outro destaque
  suave (`config/pedidos.yaml > trocas_sem_alvo`). Pedir de novo no mesmo ponto traz outro, nunca um já recusado.
- **Quando o app não faz, ele diz por quê**: segundo depois do fim do vídeo, texto que o CFM/Anvisa não permite (não
  entra, e a tela mostra o motivo), nada perto do segundo dito (a tela lista o que existe e onde), faltou o segundo.
- **Pedido com tempo é só daquele ponto**: "aos 10 segundos tira os efeitos", "no começo tira os efeitos" e "no final
  tira o efeito" mexem só ali. Só a frase sem tempo ("tira os efeitos", "menos efeitos", "legenda maior") vale para o
  vídeo todo e vira padrão dos próximos. "Tira os efeitos e deixa só o texto" não toca no texto
  (`config/pedidos.yaml > manter`). "Aos 10 tira o efeito e coloca um zoom": o segundo pedido vale para o mesmo segundo.
- **"Melhore" não é "nunca mais use"**: trocar um efeito por "mude, troque, melhore" tira o efeito só daquele ponto
  daquele vídeo. Só "tira o efeito" conta para o efeito sair dos próximos vídeos (duas vezes).
- **Texto de tela pedido por escrito**: além do revisor geral, quantidade prometida e prazo de resultado são recusados
  na hora ("Emagreça 10 kg em 30 dias", "Resultado em 3 sessões"): `config/pedidos.yaml > texto_proibido`. Texto entre
  aspas chega inteiro ao revisor ("Antes e depois da paciente" é recusado).
- **O painel não trava mais na segunda tarefa**: a prévia pedida depois de qualquer outra tarefa da mesma sessão ficava
  sem resposta e os projetos paravam de abrir (trava do painel, `divine_studio/painel.py`). Corrigido. Além disso, o
  botão da prévia continua à vista enquanto houver mudança não renderizada, projeto ainda abrindo avisa, e erro
  inesperado de qualquer botão aparece na tela.
- **Fontes**: "gostei das fontes da versão 2, padroniza" faz da combinação a versão 1 dos próximos vídeos (as outras
  versões continuam testando alternativas; "testa outras fontes" segue valendo). "Não gostei das fontes da versão 3"
  troca as fontes dessa versão e tira a combinação do rodízio dos próximos. "Gostei das fontes, mas testa outras" faz as
  duas coisas. Frase sobre tamanho ou cor da letra, ou "não quero mais testar outras fontes", não mexe no que foi
  aprendido (`config/pedidos.yaml > fontes.nao_e_combinacao`).
- **★ O que já aprendi com você**: no cartão "Ideia e pedidos", a lista dos padrões guardados (legenda, ritmo, trilha,
  fontes, efeitos que não entram mais) com o botão **Esquecer** em cada um. O que é esquecido fica anotado em
  `projetos/.padroes_aprendidos.json` (`esquecidos`), nada é apagado.
- **Efeito tirado duas vezes sai de todos os pontos automáticos** (abertura, meio, pausa antes do CTA e troca do segundo
  zoom), não só do sorteio do meio. Repetir o mesmo pedido antes de gerar a prévia não conta duas vezes.
- **Vídeo sem fala com a mesma medida do falado**: um zoom por vídeo e mais respiro entre os efeitos automáticos
  (`config/viral.yaml > equilibrio.vale_sem_fala` e `intervalo_sem_fala_x`). Antes, 35 s sem fala saíam com 12 efeitos
  e 5 ou 6 zooms. O Vídeo Épico continua denso de propósito.
- **Edição automática**: cada versão ganha um hook de uma frase diferente (a tentativa repetida na gravação não ocupa
  duas versões) e a ideia escrita puxa as frases da fala que vão para a tela (`config/roteiros.yaml > fala.peso_ideia`
  e `gancho_parecido`).

## Base segura: nada se perde, o painel sempre responde, Parar e tema pela fala (15/11/2026)

- **Projeto que não se perde** (`divine_studio/guardar.py`): o projeto.yaml é gravado por troca atômica (quem lê nunca
  encontra o arquivo pela metade) e uma gravação por vez por projeto (Mac e iPhone salvando juntos não apagam a mudança
  um do outro). Além de `trabalho/projeto.yaml.anterior`, fica um retrato em `trabalho/historico/` no máximo a cada
  10 minutos de edição (`config/preferencias.yaml > historico_projeto`); nenhum retrato é apagado. Para voltar:
  `python3 -m divine_studio restaurar <pasta> --listar` e `python3 -m divine_studio restaurar <pasta> [retrato]`
  (o projeto atual vira retrato antes de voltar).
- **O painel sempre responde**: um erro que ninguém previu vira uma frase clara na tela, e o detalhe fica em
  `projetos/.erros_painel.log` (só no Mac; mande esse arquivo para o Claude). Em Nova edição, a saúde do app ganhou
  duas linhas: "Regras do app (config)", que aponta o arquivo e a linha de um YAML com erro de escrita, e "Painel sem
  erro nas últimas 24 h". Sem conexão, a tela diz o que conferir no lugar de "Load failed".
- **Parar** na janela da tarefa: encerra a edição automática, a prévia ou a final na hora (o render das versões e o
  FFmpeg saem juntos). O projeto e as prévias que já existiam ficam como estavam. Fechar o painel também encerra as
  tarefas. Com tarefa rodando, ⟳ Atualizar espera: antes, atualizar no meio deixava o render rodando sem dono.
- **Tema pela fala**: vídeo solto com nome de câmera (IMG_4032) não sai mais com selo vazio e fechamento genérico. O
  título manda quando cita o tratamento; sem isso, vale o tratamento que domina a fala (`config/roteiros.yaml >
  tema_pela_fala` e `na_fala` de cada tema). Na dúvida entre dois tratamentos, fica sem selo: nunca com o selo errado.
  O tema reconhecido fica em `tema:` no projeto e é o mesmo para os hooks do banco, a copy do teleprompter e o anúncio.
- **Regra nova sem perder os comentários**: `python3 -m divine_studio regra "..."` acrescenta a regra no fim de
  `config/preferencias.yaml` sem regravar o arquivo (antes, a primeira regra apagava todos os comentários dele).
## Rodada de confiabilidade (15/11/2026)

- **O painel sempre responde.** Um erro que ninguém previu (projeto.yaml com erro de escrita, arquivo que sumiu, disco
  cheio) não derruba mais a conexão: a tela mostra uma frase clara e o detalhe técnico fica em
  `projetos/.erros_painel.log` (só no Mac, nunca passa de ~500 KB). É esse arquivo que se manda para o Claude quando
  algo repetir.
- **A tarefa fecha sozinha.** Se o iPhone bloquear a tela no meio da exportação, a final termina, a aprovação fica
  registrada e o projeto fica livre para a próxima tarefa (antes, só fechava quando a tela voltava a consultar).
- **Código do iPhone com limite.** 8 códigos errados no mesmo aparelho (ou 40 somando todos) fecham a entrada por 10
  minutos. Quem já entrou continua usando; no Mac nada muda.
- **Só o painel manda no painel.** Um pedido de gravação que venha de outro site aberto no navegador é recusado.
- **Textos tirados da fala** (`config/roteiros.yaml > fala`): apresentação ("Oi, eu sou...", "Hoje eu vou falar
  de...") nunca vira mensagem na tela nem hook; o dourado fica na palavra forte e não começa em "de", "com", "que" (a lista
  está em `destaque_nao_comeca_em`); o zoom no número só entra em frase que passa no revisor.

## Acervo: as imagens da pasta toda ligadas ao app (18/11/2026)

Toda vez que o painel abre, o app varre a pasta Divine Medical Spa Marketing (só relê o que mudou), cataloga cada
imagem (tamanho, categoria, clara ou escura, feita com IA) e **abastece a Biblioteca sozinho**:
- **Logos**: a maior versão de cada logo (a pasta "Logos Divine HD" tem prioridade) vai para `assets/marca`. Se
  trocar uma menor por uma maior, a antiga fica em `_arquivo/assets/`. A Saúde do app avisa se alguma logo está em
  baixa resolução.
- **Fundos do Canva (IA)**: imagem vertical com "fundo" no nome ou na pasta, feita com IA, entra em `assets/fundos`
  e passa a girar nos Stories Liquid Glass. Imagens novas do Canva: solte em **assets/canva** (ou em qualquer pasta
  com "canva" no nome).
- **Busca**: na tela Biblioteca, o cartão "Acervo" procura por palavras ("laser co2", "fundo esferas") e filtra as
  feitas com IA. Pela linha de comando: `python3 -m divine_studio acervo --buscar "laser co2"`.
- **No vídeo**: no campo Ideia e pedidos, "Aos 8 segundos coloca a foto do laser co2" acha a imagem no acervo e põe
  no ponto. Sem imagem com essas palavras, o app avisa em vez de pôr um efeito vazio.

Regras em `config/acervo.yaml` (pastas ignoradas, palavras de cada categoria, como reconhecer cada logo). O índice
fica em `assets/.acervo.json`, só no Mac. Nada é movido nem apagado da pasta original.

## Ideia e pedidos: um campo só para o roteirinho e para as mudanças (18/11/2026)

- **Antes de gerar**: na tela inicial, embaixo de "solte aqui o vídeo bruto", o campo **Ideia do vídeo**. Escreva ou
  dite o roteirinho (o que o vídeo aborda, o que quer passar). A edição automática segue a ideia: reconhece o tema,
  escolhe as frases da fala que têm a ver e, em vídeo sem fala, escreve os textos da tela a partir dela. Com a chave
  do Claude, a ideia vai junto com a transcrição para ele escrever as 3 versões.
- **Depois de gerar**: o mesmo campo fica no projeto como **Ideia e pedidos** (no Estúdio, no alto da coluna da
  direita). Escreva ou dite o que mudar, uma frase por pedido: "Aos 10 segundos tira o efeito", "Em 0:12 troca o texto
  por Pele firme", "Coloca um zoom aos 8 segundos", "Aos 6 segundos troca o efeito por luz dourada", "Legenda mais
  para baixo", "Legenda maior", "Menos efeitos", "Tira a trilha", "Testa outras fontes". O app diz o que fez, o que
  não entendeu e oferece **▶ Gerar a prévia** com as mudanças. Palavras e apelidos em `config/pedidos.yaml`.
- **Aprende**: todo ajuste geral (legenda, ritmo, trilha, sons) vira padrão dos próximos vídeos, sem pedir de novo.
  Efeito tirado duas vezes sai do sorteio. A combinação de fontes da versão que você aprova vira a da V1 nos
  próximos; V2 e V3 seguem testando as outras duplas (ou outras ainda, com "testa outras fontes").
- **🎨 Elemento do Canva**: monta o pedido no padrão Liquid Glass (com a ideia e o segundo do vídeo) e copia para
  colar no Claude com o Canva conectado. A imagem volta para os vídeos brutos do projeto e entra pelo efeito "Foto que
  entra na fala". O app não fala com o Canva sozinho.
- **Padrão Glass Glow**: toda edição nova sai no estilo `glass` (legenda em placa de vidro com a palavra-chave
  dourada, títulos nas duplas Vogue, Coroa e Revista), com a **cor original da gravação** (sem correção automática,
  vinheta nem grão; `config/preferencias.yaml`, `acabamento.cor_original`) e **um zoom por vídeo, no máximo**
  (`config/viral.yaml`).
- **Botões**: "▶ Ver como ficou (com meus ajustes)" mantém o que você mexeu e só renderiza de novo. "✦ Edição
  automática (refaz do zero)" recomeça do vídeo bruto e da ideia e substitui os ajustes. Com uma tarefa rodando, os
  botões avisam e a janelinha da tarefa não some mais (fechar só encolhe).

## Stories no Liquid Glass Divine (14/11/2026)

Segue o portfólio de identidade visual (resumo em `docs/IDENTIDADE_VISUAL.md`). Fundo de joalheria 3D do banco
(`assets/fundos`: ouro líquido, vidro e diamantes só nos cantos, centro escuro livre, nunca o mesmo fundo duas vezes
seguidas), cartão de vidro líquido no centro (refrata o fundo, aro luminoso duplo, brilhos nos cantos), cabeçalho tipo
tweet (avatar com aro dourado, nome e @) e três vozes: frase em Poppins Light, palavra-chave em Poppins Bold em CAIXA
ALTA dourada com brilho, fecho em Lora itálico. Sai nas versões escura e clara para o teste A/B. Tudo fora das zonas
mortas; figurinhas entram nativas pelo app.

    python3 -m divine_studio stories-glass <stories.yaml> [--saida pasta]

Exemplo completo (rodada 10, E1 a E5b): `docs/exemplos/stories_liquid_glass_rodada10.yaml`. Campos de cada Story:
`frase`, `chave`, `blocos` (`lista`, `opcoes`, `linhas`, `escala`, `texto`), `fecho`, `chamada` e, se quiser, `fundo`.
Paleta, fontes, vidro e banco de fundos em `config/identidade.yaml`, seção `liquid_glass`.

## Identidade visual e checklist do algoritmo em toda peça (14/11/2026)

As regras das skills **divine-algoritmo**, **divine-plano-crescimento** e **divine-postar-metricool** agora são do
app, num lugar só: `config/identidade.yaml` (mudou a skill, muda lá).

- **Aba Marca** no Estúdio (e "Padrão Divine: X de Y" no cartão de cada versão, no iPhone): o checklist antes de
  aprovar e agendar. **Algoritmo**: abertura de identificação nos 3 s, quem fala aparece como médico e como quem
  resolve o problema, gancho em 3 camadas (falado, escrito diferente da fala, visual, sonoro), "Já me segue" nos 5 s,
  pergunta de opinião no fim, duração de 13 a 35 s. **Identidade visual**: legenda na altura do peito, 1 palavra
  dourada por frase, texto com maiúscula, sem travessão e sem isca ("comenta EU QUERO"), capa pronta.
  **Legenda do post**: 1ª linha até 125 caracteres, pergunta, 📍 endereço, aviso de resultados, assinatura e 8 a 12
  hashtags. **Compliance** por último, prevalecendo sobre tudo. Cada item que falha diz o que ajustar.
- **📸 Capa neste quadro** (aba Marca): pare o vídeo num quadro bonito (boca fechada, sorrindo) e a capa sai em
  `saida/capa_<versão>.jpg`, com o quadro limpo (sem a legenda gravada), a logo e o título do hook no topo, fora das
  zonas mortas. É a capa para o Metricool e para a grade do perfil.
- **Stories** (carrossel e post no formato Stories): nada nas zonas mortas do Instagram (250 px em cima e 340 px
  embaixo, em 1080x1920): logo, texto, pontinhos e rodapé ficam dentro.
- **Legenda do post**: assinatura do perfil que posta (@drdanielmendess: "Dr. Daniel Mendes · CRM/SP 186.470 · RQE
  105302 · RQE 130995"; @dvmedicalspa: "RT: Dr. Daniel Sampaio Mendes, CRM/SP 186.470") e pergunta de opinião no fim.
- **Calendário**: ao agendar, o app avisa se o perfil já tem post de feed naquele dia, contando a collab (post do Dr.
  Daniel ocupa também o feed das duas contas da Divine). Stories não contam. Dá para agendar mesmo assim, mas ele
  pergunta antes.

## Estúdio: a tela de edição profissional no computador (10/11/2026)

Inspirada nos editores com agentes trabalhando ao vivo. Abre sozinha quando você abre um vídeo no computador (tela com
pelo menos 1100 px); no iPhone continua a tela simples. O botão **▣ Estúdio**, no alto do projeto, liga e desliga, e
**◧ Tela simples** volta ao passo a passo (o app lembra a sua escolha).

- **Barra de cima**: os 8 agentes da edição (Transcrição, Roteirista, Cortes, Legendas, Ritmo e SFX, Compliance,
  Previsão, Render). Durante uma tarefa eles acendem conforme agem. Ao lado: **⚡ Prévia automática**, Salvar,
  **✦ Edição automática** e **✓ Aprovar esta** (aprova a versão que está no monitor e exporta a final).
- **Mídia** (esquerda): as versões V1, V2, V3 e IA com capa e "de 100 pessoas, quantas chegam ao fim" (toque para pôr
  no monitor), os vídeos brutos (soltar, usar, tirar, descartar) e **Efeitos · SFX**: botões que põem um efeito
  equilibrado ou um som exatamente na agulha.
- **Fonte e Atividade dos agentes**: o vídeo bruto e o registro do que cada agente fez, linha por linha, ao vivo
  durante a tarefa; parado, mostra o resumo da edição (blocos de legenda, efeitos, travas de compliance, previsão).
- **Programa** (centro): o vídeo da versão com timecode. Enquanto toca, etiquetas coloridas mostram qual agente agiu
  naquele instante (hook, texto, efeito do ritmo, legenda, ponto "!").
- **Scopes**: forma de onda (luz), vetorscópio (cor, com a linha do tom de pele) e nível do som, medidos do vídeo de
  verdade enquanto toca. **Retenção prevista** da versão com a agulha andando junto, as zonas de risco e a frase
  "De 100 pessoas…". **Pontos !**: a lista da versão; um toque leva ao segundo e abre a correção.
- **Inspetor** (direita): **Ajuste** (o que você tocou na linha do tempo), **Cor e áudio**, **Textos** (hook e fontes
  por versão, mensagens, fechamento) e **Aprovar e postar** (o passo a passo e o cartão de aprovar e postar). Quando
  uma prévia termina, ele abre sozinho em "Aprovar e postar".
- **Linha do tempo** (embaixo): a mesma de antes (Vídeo, Texto, Legendas, Efeitos, Áudio, "!"), com as ferramentas.
- **⚡ Prévia automática**: ligada, cada ajuste na linha do tempo espera 4 s parado, salva e gera a prévia só da versão
  que está no monitor (mais rápida que as 3). Fica desligada até você ligar.

Regras da tela em `config/estudio.yaml` (largura mínima, efeitos e sons rápidos, agentes, espera da prévia automática).
Nada muda no que é exportado: o Estúdio só reorganiza as mesmas ferramentas.

## Pontos "!" na linha do tempo, previsão de público e dublagem de trecho (08/11/2026)

- **"!" na linha do tempo** (aba Ajustar) e no cartão de cada versão do passo 3: cada ponto mostra o segundo, o
  motivo e o que fazer com um toque. Os pontos são **da versão** que está na linha do tempo (seletor "Versão na linha
  do tempo"; tocar em "Resolver na linha do tempo da V2" no passo 3 já abre a V2). Cores: vermelho = refazer (pode
  quebrar o engajamento) ou compliance (não dá para ignorar), laranja = **confira esta frase** (pode ser promessa),
  dourado = **possivelmente dublar** (fala difícil de entender, voz baixa, frase recomeçada), cinza = vale conferir
  (fala corrida, efeitos demais, leitura antiga do Higgsfield). Ações: ✦ pôr o efeito proposto, ✂ tirar a frase (vai para
  `remover_trechos`), 🎙 dublar este trecho, Aa corrigir a legenda, Ignorar (guardado em `alertas_ignorados`).
  Regras e limites: `config/alertas.yaml`; código: `divine_studio/alertas.py`.
- **🎙 Dublar este trecho**: abre o gravador com a frase no teleprompter, começando no segundo certo e mostrando
  quantos segundos o trecho tem. Só aquele trecho fica com a voz original muda (`audio.dublagem[].fim`); o resto do
  vídeo mantém a sua voz, e a legenda passa a ser a da gravação nova. Ao enviar, o app tira o silêncio do começo e do
  fim da gravação e ajusta até 15% de velocidade, sem mudar o tom, para caber no trecho (`config/preferencias.yaml >
  dublagem`). Se mesmo assim passar, a voz original fica muda até o fim da gravação e o painel avisa; se ficar curta
  demais, também avisa. A gravação inteira fica guardada em `trabalho/dublagem/voz_*.wav`.
- **Dublagens e efeitos presos à fala** (`divine_studio/ancoras.py`): cada dublagem e cada efeito guarda as palavras
  do trecho. Depois de um corte (✂ Tirar esta frase, corte limpo), a prévia seguinte põe cada um onde as palavras
  dele estão agora e grava os segundos novos no projeto.yaml. Se a frase saiu do vídeo, o item fica de fora daquela
  edição (nada é apagado) e aparece um "!" "A dublagem ficou de fora". ✂ num projeto sem corte limpo liga
  `corte_limpo: so_frases`: só as frases marcadas saem, sem mexer em pausas e muletas.
- **✓ Aprovar** só anota o pedido. A versão conta como aprovada, gostei e validada (Galeria e aprendizado) quando a
  final sai pelo revisor. Se a final for barrada, o cartão da versão diz por quê.
- **🎙 Gravar o pedido final**: entra logo depois da última palavra, soma à sua voz (não cala nada) e pode seguir por
  cima do cartão final.
- **🎬 Regravar** (abertura longa, fala corrida): dublar não muda o tempo da imagem, então esses pontos pedem gravar o
  vídeo de novo, com o texto pronto para copiar.
- **Compliance na fala, em três camadas** (`compliance.achados_na_fala`, regras em `config/compliance.yaml`):
  Antes de conferir, os números falados viram algarismos ("em duas semanas" = "em 2 semanas"), para a mesma promessa
  ter o mesmo nível dos dois jeitos.
  1. **Vermelho** (porcentagem, também falada; promessa direta como "você vai perder 5 kg"; prazo + resultado + alvo do
     tratamento na mesma frase, como "na primeira sessão a gordura some" ou "em quinze dias você vê a diferença"):
     trava o ✓ Aprovar, a final e o postar sozinho até a frase sair ou ser dublada. Não se ignora.
  2. **Laranja, "Confira esta frase"** (prazo ou quantidade sem alvo de tratamento, que também aparece em frase
     correta: "o roxinho desaparece em três dias"; e o vermelho que vem negado, como "nenhum tratamento tem resultado
     garantido", ou como orientação, "antes e depois da sessão, beba água"): trava até você tocar em **✓ Conferi:
     é informação, não promessa** (fica anotado em `compliance_conferido`, com a data), tirar ou dublar. Exame,
     consulta, retorno e medidas não perguntam. A frase também é conferida junto com a seguinte, para pegar a promessa
     cortada por uma pausa.
  3. **Toda saída da final pelo app** (🤖 postar sozinho, 🚀 Publicar agora e ⬇ Salvar no iPhone) pede que você leia
     a fala inteira da final uma vez. O revisor por regras pega os jeitos comuns de prometer, não todos; antes de ir ao
     ar, uma pessoa leu. Se a final mudar, o app pede a leitura de novo. Cada final grava `trabalho/fala_final_<versão>.json` (a fala
     e o arquivo da final daquela versão): postar a V1 confere a fala da V1, e só se for do mesmo arquivo que vai ao ar.
- **Vídeo com fala sem transcrição** (modelo de fala ausente ou com falha): o "!" vermelho **"A fala deste vídeo ainda
  não foi lida"** aparece no começo da linha do tempo, e o ✓ Aprovar, a final e o postar ficam travados até a
  transcrição existir (🎤 Instalar a transcrição). O app sabe que há fala pelo som de cada bruto (`tem_fala`, gravado
  pela edição automática), não pela legenda ligada: sem transcrição a edição automática desliga a legenda e o corte
  limpo, e antes a fala passava sem ninguém ler. As prévias continuam saindo, para você ver a edição.
- **Quem desmente uma promessa** ("é mito que a celulite some em duas semanas", "cuidado com quem promete que...", "a
  gordura não some em uma sessão") pede **Confira**, não trava sem saída. Duas frases inteiras seguidas ("O retorno é
  em duas semanas." "A celulite melhora com o tratamento certo.") não viram uma promessa juntas.
- **👥 Previsão de público** em cada versão do passo 3: "De 100 pessoas, cerca de X passam dos 3 s, Y chegam à metade
  e Z veem até o fim". É uma estimativa para comparar as versões. Três tipos de público (`config/previsao.yaml`).
  Depois de 3 peças postadas com o tempo médio assistido (puxado do Instagram, ou digitado em Programação > Postado:
  "seg. assistidos"), o **ritmo de saída** se ajusta para o modelo reproduzir o tempo médio real das suas peças, por
  perfil, sempre com a previsão da final **que foi ao ar** (congelada ao marcar como postado em
  `trabalho/previsao_postada_<versão>.json`; prévias novas não mudam a conta). Só o tempo médio é calibrado (é a única medida que a Meta entrega); 3 s, metade e por público continuam
  estimativa e aparecem arredondados de 5 em 5. Reels curto que roda em loop (tempo médio acima de 85% da duração,
  porque o Instagram conta as repetições) fica fora da calibração e a frase diz quantas peças ficaram de fora. A peça
  que segura muito, mas não é loop (60 s com 37 s de média), **entra** e puxa a previsão para cima.
- **Aprendizado**: a retenção de cada peça é "tempo médio real / o que o modelo esperava para aquele vídeo" (um vídeo
  curto não ganha só por ser curto); loop não conta como retenção; o alcance é comparado na mesma idade (7 dias), e
  um post com menos de 3 dias ainda não entra nessa comparação (`config/preferencias.yaml > aprendizado`).
- **Equilíbrio**: com fala, o efeito do meio nasce do que a frase diz, sem sorteio: pergunta aproxima, alerta bate,
  virada muda a luz, dado foca, nome do tratamento revela com brilho. Frase sem motivo fica sem efeito; no máximo 2 a
  cada 10 s (`config/viral.yaml > equilibrio.por_motivo`). Cada motivo tem 3 efeitos ou mais que o modo viral permite: V1, V2 e V3 usam um diferente na mesma frase,
  e a versão IA percorre os mesmos efeitos em outra ordem (pela posição da versão, não pelo número do nome).
- **Higgsfield na linha do tempo**: a leitura do Virality Predictor só vira "!" na versão e no render que foram
  analisados. Depois de tirar uma frase e gerar de novo, ela vira um aviso cinza "leitura de uma prévia antiga".
- **Transcrição**: `modelo_whisper: auto` usa o modelo preciso (`large-v3-turbo`) só quando ele já foi baixado pelo
  botão **🎯 Transcrição mais precisa** do passo 3 (1,6 GB, uma vez, com o passo a passo visível); até lá, o rápido
  (`small`). Uma edição nunca fica parada baixando o modelo. Se o preciso levar mais de 90 s por minuto de fala no
  Mac, as próximas voltam para o rápido sozinhas (`projetos/.transcricao_estado.json`). Brutos já transcritos não são
  refeitos sozinhos (mudaria os cortes de uma edição já aprovada): `transcrever <pasta> --refazer`. Também: silêncio
  ignorado, nomes da clínica como dica e correções que valem em todo projeto (`config/preferencias.yaml > transcricao`).
- **Aprendizado pela retenção**: o tempo médio assistido (da API ou digitado) dividido pela duração entra na nota de
  cada peça, comparado com a mediana das suas peças; "linha cai em" antes de 3 s tira ponto do hook. Isso muda o que o
  sorteio de hooks, fontes e efeitos e a versão IA preferem (`config/preferencias.yaml > aprendizado`).

## Começar a usar (modo simples, 07/11/2026)

1. Dois cliques em `Divine Studio.command`. Na primeira vez depois desta atualização ele prepara o Python próprio do app
   (Python 3.12 em `.venv`, porque o Python do Xcode é antigo) e instala a transcrição: leva alguns minutos. Se aparecer
   aviso, feche e abra de novo.
2. Tela inicial: **solte o vídeo bruto** no quadro (escreva o tema se quiser). O app cria o projeto, envia, transcreve,
   corta, escreve hooks e textos pela sua fala, põe legenda e gera as versões V1, V2, V3 e IA (a aposta do app).
3. No projeto, assista e toque em **✓ Aprovar esta** na melhor. O app exporta a final e guarda o que você gostou
   (fontes, hook, sons, duração): as próximas edições e a versão IA puxam para isso.
4. **Postar**: Baixar o vídeo, Copiar a legenda do post, ✓ Já postei (com o link, o app aprende com as visualizações).
5. **💡 Para a próxima ficar ainda melhor**: o que regravar ou trocar na fala (abertura lenta, apresentação antes do
   assunto, sem pedido no final), o que cortar e o que já funcionou com você. **✦ Pedir mais ideias ao Claude** (com a
   chave da API) e **🔮 Análise de viralidade (Higgsfield)**: copia o pedido para colar no Claude, que roda o Virality
   Predictor e devolve a leitura para o projeto.

Ajustes finos: aba **Ajustar** (linha do tempo, textos, **Aa Estilo legenda**). Laboratório, Radar, Crescimento, IA,
Referências, Imagens, TV, Storyboard e o projeto.yaml continuam no app, em **⋯ Mais ferramentas** (topo).

Prévias em paralelo: cada versão renderiza num processo, até 4 juntas (uma por núcleo, com limite pela memória do Mac), então as 4 saem juntas, em menos tempo do que de duas em duas.

## "O app ainda não entende a sua fala" (08/11/2026)

Aparece quando a transcrição não está no Python que roda o painel. No projeto, toque em **⬇ Instalar a transcrição
agora** (ou `python3 -m divine_studio instalar-fala`): o app arranja o uv (pelo pip ou pelo instalador oficial), cria o
Python 3.12 do app em `.venv` (sem uv, usa o Python do Homebrew), instala as bibliotecas uma por uma, baixa o modelo de
fala e **reabre o painel sozinho** no Python novo. Daí em diante o painel sempre abre nele, mesmo que o
`Divine Studio.command` comece pelo Python do Mac. Se parar com erro, a janela da tarefa mostra cada passo: mande um
print. Alternativa sem instalar nada: transcrição na nuvem com `ASSEMBLYAI_API_KEY`.

## No iPhone (08/11/2026)

O app roda no Mac; o iPhone é o controle. O `Divine Studio.command` já abre liberado para o iPhone.

1. No Mac, toque em **📱 iPhone** no topo do painel: aparece um **QR code**. Aponte a Câmera do iPhone (mesmo Wi-Fi).
   O endereço usa o nome do Mac (`http://<nome-do-mac>.local:8765`), então não muda quando o roteador troca o IP.
2. Primeira vez: digite o código de 6 dígitos. Depois, **Compartilhar ⬆ > Adicionar à Tela de Início**: vira um app.
3. Solte o vídeo (barra de progresso; deixe a tela acesa até terminar), aprove, toque em **Baixar** (abre o vídeo:
   Compartilhar > Salvar Vídeo vai para o Fotos) e **Copiar a legenda** (funciona no Safari mesmo sem https).
4. Fechou o Safari no meio da edição? Ao voltar, a tela atualiza sozinha com o que ficou pronto.

O Mac não dorme enquanto o painel está aberto (`caffeinate`; a tela pode apagar), então o iPhone sempre alcança o Mac e
as automações continuam. **Fora de casa (4G):** mande o vídeo para `Google Drive > Divine Studio > Entrada` pelo app do
Drive: o Mac cria o projeto, edita pela fala e gera as versões sozinho (automação "Vídeo do celular já sai editado");
quando voltar ao Wi-Fi, é só aprovar. Para abrir o painel na rua, instale o **Tailscale** (grátis) no Mac e no iPhone:
o painel mostra o endereço dele também. Aviso no celular quando a edição termina ainda não existe (precisaria de https);
dá para ligar a regra "Avisar no Zapier" para mandar um WhatsApp.

## Instalação no Mac (uma vez)

```bash
cd "~/Documents/Claude/Projects/Divine Medical Spa Marketing"
brew install ffmpeg                       # se ainda não tiver
# o Divine Studio.command faz tudo sozinho (Python 3.12 em .venv, bibliotecas, transcrição e 86 fontes)
python3 -m divine_studio verificar        # confere tudo
```

Transcrição na nuvem em vez da local: `export ASSEMBLYAI_API_KEY=...`. Limpeza de voz com IA para ruído pesado: `export ELEVENLABS_API_KEY=...` (sem a chave, usa a redução de ruído do próprio FFmpeg).

## Painel (o jeito mais fácil)

`python3 -m divine_studio painel` abre `http://127.0.0.1:8765` (só na sua máquina): criar projeto, arrastar os brutos, escolher template, revisar, ver o corte, gerar prévias, comparar as versões lado a lado, aprovar e exportar a final, copiar a legenda e ensinar regras novas. Usa só a biblioteca padrão do Python.

**Atualizar:** os dois `.command` baixam sozinhos a versão nova do GitHub (ramo `claude/ola-8lmaep`), fecham o painel antigo e abrem o novo. No painel, o botão ⟳ Atualizar faz o mesmo sem sair. Arquivos seus que seriam trocados vão antes para `_arquivo/atualizacao-<data>/`; vídeos e fontes não são tocados. Pasta antiga sem git: `python3 divine_studio/atualizar.py` liga ao GitHub (ou rode o comando de instalação da atualização que o Claude passou).

No iPhone: `Divine Studio iPhone.command` (ou `painel --celular`) libera o painel na rede Wi-Fi com um código de 6 dígitos; no Safari, Compartilhar > Adicionar à Tela de Início.

Aba **Edição** do painel: linha do tempo sobre a prévia (efeitos e mensagens no segundo exato, arrastando; ponto do círculo/zoom com um clique no vídeo; vermelho quando dois itens disputam o mesmo momento), hook e combinação de fontes por versão com amostra visual, e textos (selo, CTA, mensagens, fechamento) sem mexer no YAML. O que tem momento fixo tem prioridade: as mensagens em sequência desviam dele.

Tags e objetivo do post no painel; botão **Formatos** (Stories, Feed 4:5/1:1, TV) gera a mesma edição em outros tamanhos (`python3 -m divine_studio formatos <pasta> [--formatos stories,tv] [--final]`); **carrossel** com rascunho por fórmula, editor de cards e exportação em PNG (`carrossel novo|exportar`, regras em `config/carrossel.yaml`).

**Biblioteca** (tela no topo do painel): pastas `assets/marca`, `assets/pessoas`, `assets/tecnologias`, `assets/clinica` e `assets/produtos`, com a lista do que cada uma precisa ter (`config/biblioteca.yaml`). O app mostra o que falta, pede dentro do projeto a foto da tecnologia do tema e usa sozinho: logo oficial em tudo, foto oficial nos cartões e na citação, foto da tecnologia na capa do carrossel e do post. Trocar uma imagem guarda a anterior em `_arquivo/biblioteca/`.

**Post estático** (imagem única): `post novo "tema"` ou "Novo post" no painel; mesmos layouts do carrossel num card só, exportado de uma vez em Feed 4:5, Stories e TV (`post exportar <pasta>`, entrega em `entregas/AAAA-MM/Posts/`).

**Antes e depois (uso interno, nunca postar)**: `antesdepois novo "título"` ou "Antes e depois" no painel. Mande os pares (antes e depois separados ou uma montagem lado a lado) e marque o ângulo: sai no padrão aprovado do Bumbum Up (fotos inteiras, mesmo tamanho, sem zoom nem corte, aviso "Uso exclusivo em consulta" e RT) em TV 16:9 (com vídeo: abertura, um ângulo por vez, grade, fechamento), Stories 9:16 e Feed 4:5. Só gera com `autorizacao_imagem: sim`; arquivos com `NAO-POSTAR` no nome, em `entregas/AAAA-MM/Uso interno (nao postar)/`, na coluna "Uso interno (consulta)" da Programação, e o painel não deixa marcar como postado ou agendado.

**Organização do painel (02/11/2026)**: menu Início · Nova edição · Projetos · Vídeos · Programação · Ideias e IA · Referências · Imagens (no iPhone, barra fixa embaixo). Início mostra atalhos por tipo, "continuar de onde parou", o que está para postar e os últimos vídeos. A lista de projetos só aparece em Projetos. Dentro do projeto: passo a passo (vídeos, ajustes, prévias, escolher, postar), "Edição automática" e "Gerar prévias" à mão e o resto em "⋯ Mais"; o projeto.yaml fica em "Avançado". **Vídeos** é a biblioteca de todos os vídeos (★ Melhores, Finais, Prévias, Postados, Todos), por projeto ou em grade, com Validar, Postei, Salvar e Editar.

**Rodada 02/11/2026 (noite)**
- **Anúncio (conversão)** (Nova edição > Anúncio): roteiro gancho com a dor, problema, solução, prova e um pedido só; texto sempre no topo (o botão do anúncio cobre a parte de baixo); cartão final com o botão ("Saiba mais ›", "Enviar mensagem", "Cadastre-se"); sai em Reels, Stories, Feed 4:5 e 1:1; copy do anúncio em 3 variações (texto principal, título, descrição, botão) em `saida/copy_anuncio.md`, revisada pelo compliance. Regras em `config/anuncios.yaml`.
- **Atenção prevista**: a cada prévia, o app mede (a cada 0,5 s) se há algo novo na tela, movimento e fala; trechos fracos aparecem tracejados em vermelho na linha do tempo e na conversa da versão, com a causa e uma proposta que se aplica com um toque. Depois de postado, o tempo médio assistido do Instagram mostra se a saída bateu com o risco previsto.
- **Edição de editor**: os efeitos automáticos caem na batida da música (trilha Divine pelo bpm; música própria pela análise do andamento) e, quando a fala cita algo que tem foto na Biblioteca (ex.: "Endolaser"), a foto entra naquele segundo num cartão dourado (b-roll automático).
- **Aprende o que evitar**: efeitos com nota negativa nas suas peças saem do sorteio do ritmo; os que funcionam aparecem mais; "Evitar ..." aparece no que o app aprendeu.
- **Tela dividida**: "♻ Usar esta mesma reação com outro vídeo" copia o projeto e troca só o vídeo analisado.

**Rodada 02/11/2026 (tarde)**
- **Cortes de vídeo longo** (Nova edição > Cortes de vídeo longo, ou `python3 -m divine_studio cortes <pasta>`): o vídeo longo vira 3 curtos (12 a 25 s), 2 médios (28 a 45 s), 1 longo (55 a 90 s), "melhores momentos" (as frases mais fortes de partes diferentes, em ordem) e 2 Stories. Com a fala transcrita, cada corte é de frases inteiras começando pela mais forte (pergunta, número, "você", palavras de força); sem transcrição, segue as pausas. Os cortes se espalham pelo vídeo. Regras em `config/cortes.yaml`.
- **Conversa sobre cada edição** (💬 nas Versões; abre sozinha depois da final): o app dá nota, veredito ("vai viralizar?") e o que mudaria nesta versão e no próximo vídeo; com a chave da IA, um comentário olhando o vídeo. Você responde com reações rápidas (vai viralizar, média, mais/menos efeitos, mais/menos sons, mais rápido/calmo, texto maior), estrelas e texto livre. Isso muda os próximos vídeos: intervalo dos efeitos automáticos, volume dos sons e tamanho dos textos (`divine_studio/feedback.py`); o texto entra em "Regras aprendidas".
- **Tela dividida** (Nova edição > Tela dividida): você em Vídeos brutos e o vídeo analisado no cartão "Tela dividida". Automático: vídeo vertical → cabecinha (vídeo em tela cheia, você no círculo do canto); quadrado → 60% vídeo, 40% você; deitado → vídeo inteiro em 50% sobre fundo desfocado. Dá para escolher.
- **Divine TV** (`/tv`, botão 📺 TV): passa em loop infinito os vídeos de TV finais e os marcados 📺 Na TV na biblioteca Vídeos, com fusão entre eles; duplo toque = tela cheia.
- **Crescimento** (menu): por perfil, seguidores (Instagram ou anotados), ritmo e projeção para 30 e 90 dias contra a meta, plano de hoje, metas da semana (Reels, carrossel, Stories, dias sem postar, envios e salvamentos por alcance) e o que o algoritmo valoriza agora (`config/algoritmo.yaml`, revisado toda semana).
- **Integrações** (Ideias e IA): 📸 Quadro na Edição tira o quadro para Higgsfield/Canva; Nano Banana edita a imagem direto do app com `GEMINI_API_KEY` (`config/integracoes.yaml`).

**Efeitos e sons virais (02/11/2026)**: 9 efeitos no estilo dos edits que mais viralizam (zoom na batida, flash branco ou dourado, glitch RGB, giro 360°, tremor de impacto, zoom blur, pulso no ritmo, revelar do desfoque, P&B que volta a cor; `divine_studio/efeitos_viral.py`), cada um com som sugerido; **velocity** no clipe (acelera, câmera lenta, acelera); 8 transições a mais (vento, pixelizar, espremer, cortina, diagonal, grãos, cinza, fatias). Kit de **sons virais** sintetizado pelo app, sem direitos autorais (boom grave, drop sub, whoosh rápido, glitch, flash, scratch, coração, zap, estalo de dedos, riser de tensão; `divine_studio/sfx_viral.py`), criado sozinho na primeira vez. O ritmo viral usa os mais elegantes; o Vídeo Épico usa todos e alterna uma transição por corte.

**Dois perfis do Instagram (02/11/2026)**: @dvmedicalspa e @drdanielmendess (`config/contas.yaml`). Cada projeto vai para o perfil do template (Daniel = @drdanielmendess, o resto = @dvmedicalspa; "Perfil do Instagram" na aba Projeto troca). Programação > Conectar Instagram aceita um token que alcança as duas Páginas ou um token por perfil (somam); métricas puxadas da conta certa; Programação e Vídeos filtram por perfil; o aprendizado e a versão IA usam o histórico do perfil (com 3+ peças). Programação mostra a semana (o que está agendado em cada dia). Avisos discretos no canto e atalhos na Edição (espaço, ← →, S, Delete, ⌘S).

**Linha do tempo estilo CapCut / Edits (02/11/2026)**: trilha de **clipes** (toque para aparar início e fim, velocidade de 0,25x a 3x, reverso, volume, zoom, sem som, transição na entrada: dissolver, corte seco, preto, flash, deslizar, subir, zoom, círculo, desfoque, radial; mover, duplicar, remover) e **✂ Dividir aqui** no ponto do vídeo. Efeitos e sons automáticos (ritmo viral e rodízio) aparecem **tracejados**; "Trazer para a linha do tempo" vira tudo item normal, editável (o projeto fica com `ritmo_fixo: true` e `sfx_automaticos: false`). Cartões **Cor e filtro** (natural, dourado, cinema, suave, clínico, filme antigo, P&B + brilho, contraste, saturação, temperatura) e **Áudio** (volume do som do vídeo, trilha liga/desliga e volume, música sua com licença). Filtros e transições em `config/edicao.yaml`.

**Padrão viral luxo** (todo Reels e Stories; `config/viral.yaml`): câmera elegante no vídeo inteiro e uma interrupção de padrão a cada 2,6 a 3,4 s (desfoque de lente, zoom, luz dourada, congelar), luz dourada na abertura e pausa antes do CTA, só onde você não colocou efeito e diferente em cada versão. A lista de retenção e as regras de cara de luxo ficam no mesmo arquivo. `ritmo: calmo` desliga; a TV fica sempre calma.

**Vídeo Épico** (`ritmo: epico`, ou "Vídeo Épico" no menu Nova edição e no seletor Ritmo): abertura com cartão 3D girando e luz dourada, chicote em cada corte, vertigem, cartão 3D, parallax e congelar a cada 1,3 a 1,9 s, câmera elegante mais forte, cor de cinema e som em cada movimento.

**Nova edição** (botão no topo da lista): Vídeo, Vídeo Épico, Stories, Carrossel, Post, TV e Antes e depois; cada um cria o projeto já no formato certo. A lista de projetos filtra por tipo.

**Galeria**: só as peças validadas (★ Validar nas versões, final exportada ou postada), com capa, vídeo tocando ao passar o mouse e "Editar" para voltar ao projeto.

**Copy para a dublagem**: "🎙 Gravar voz aqui" abre a copy sugerida (sua copy salva, o *COPY.md do projeto ou montada do gancho, mensagens e fechamento), editável, com "✦ Melhorar com IA"; ao gravar, a copy rola num teleprompter com contagem de 3 s.

**Importar o que já existe**: `python3 -m divine_studio importar ["<pasta Divine Medical Spa Marketing>"] [--simular] [--copiar]` (ou "Trazer o que já existe" em Nova edição). Cada tema vira um projeto com atalhos para os brutos e editados, "Pronto para postar" entra aprovado, legendas e copies vêm junto. Nada é movido nem apagado; rodar de novo só acrescenta.

**Efeitos 3D e espaciais** (na linha do tempo, com miniatura): câmera elegante (perspectiva + zoom que deriva devagar), cartão 3D (o vídeo vira um cartão de borda dourada que inclina ou gira), parallax 2.5D e efeito vertigem (o fundo anda/aproxima e a pessoa fica; precisam do recorte com mediapipe), transição chicote (whip pan com borrão de movimento), congelar e aproximar, desfoque de lente (modo retrato) e luz dourada (light leak). `camera_elegante: true` no projeto (ou "Câmera elegante" no painel) aplica a câmera no vídeo inteiro, mudando a direção a cada take. Código em `divine_studio/efeitos3d.py`.

**Qualidade máxima** (`qualidade: maxima` ou "Qualidade máxima" no painel): estabilização vid.stab em 2 passes, redução de ruído (hqdn3d ou nlmeans forte), upscale até a resolução da peça (Real-ESRGAN com IA se `realesrgan-ncnn-vulkan` estiver instalado; senão Lanczos + nitidez) e câmera lenta suave (minterpolate) nos clipes com `velocidade` menor que 1. Cache em `trabalho/qualidade/`; ajustes em `config/exportacao.yaml > qualidade`.

Incorporado das skills Divine (01/11/2026): fontes no padrão CAIXA ALTA em degradê dourado + cursiva (O1 a O6, rodízio em `config/fontes.yaml`), legenda da fala com palavra falada maior e palavra-chave em Lora itálico, voz com a cadeia da video-pro e −14 LUFS no Instagram (−16 na TV), grão fino, revisão anti cara de IA e dobra de 125 caracteres, CORTE com "Leia na legenda", durações do pacote da skill de categorias, 5 efeitos da skill dos 17 (gancho digitado, prompt, CTA WhatsApp, frame de título, chip; códigos D01 a D17 em `config/efeitos.yaml`).

## Uso

```bash
# edição automática: com os vídeos em bruto/, monta o projeto.yaml inteiro (tema, cortes, hooks, textos)
# e já gera as 3 prévias; textos por tema em config/roteiros.yaml
python3 -m divine_studio auto projetos/2026-10-28_co2-no-corpo --previa

# 1. criar o projeto (pasta com bruto/, trabalho/, saida/ e projeto.yaml modelo)
python3 -m divine_studio novo "co2 no corpo"

# 2. colocar os vídeos em projetos/AAAA-MM-DD_co2-no-corpo/bruto/ e conferir cada um
python3 -m divine_studio info projetos/2026-10-28_co2-no-corpo/bruto/IMG_1234.MOV

# 3. preencher o projeto.yaml (clipes, hooks das 3 versões, mensagens, fechamento, legenda)

#    vídeo falado: ligue corte_limpo e legendas no projeto.yaml e confira o corte antes
python3 -m divine_studio transcrever projetos/2026-10-28_co2-no-corpo   # texto em trabalho/transcricao.md
python3 -m divine_studio cortar projetos/2026-10-28_co2-no-corpo        # o que sai e o que fica em trabalho/cortes.md

#    hooks: sortear 3 do banco (positivo, curiosidade, negativo) ou cadastrar um novo
python3 -m divine_studio hooks sortear --tema "laser co2"
python3 -m divine_studio hooks novo "Frase do hook / com *destaque.*" --tipo curiosidade

# 4. revisar o compliance antes de renderizar
python3 -m divine_studio revisar projetos/2026-10-28_co2-no-corpo

# 5. prévia rápida e, depois de aprovada, a versão final
python3 -m divine_studio editar projetos/2026-10-28_co2-no-corpo --rapido
python3 -m divine_studio editar projetos/2026-10-28_co2-no-corpo

# só algumas versões
python3 -m divine_studio editar projetos/2026-10-28_co2-no-corpo --versoes V1,V3

# vários brutos do mesmo procedimento: pacote por categorias (longo, médio, curto, ultracurto, viral, POV,
# cortes, bastidores, TV e Stories), cada peça numa pasta com nome claro
python3 -m divine_studio pacote projetos/2026-10-28_co2-no-corpo --renderizar --rapido
python3 -m divine_studio pacote projetos/2026-10-28_co2-no-corpo --categorias reels-curto,tv

# legenda do post (também sai sozinha no editar quando o projeto não tem legenda)
python3 -m divine_studio legenda projetos/2026-10-28_co2-no-corpo

# efeitos EC/EV: lista e prancha com todos
python3 -m divine_studio efeitos
python3 -m divine_studio efeitos --prancha prancha_efeitos.jpg

# registrar um ajuste como regra permanente
python3 -m divine_studio regra "Texto do CTA antecipado sempre em duas linhas no máximo"
```

Saída de cada projeto:
- `saida/AAAA-MM-DD_reels_<tema>_V1_<hook>.mp4` (e V2, V3); `_autorizacao-pendente` no nome quando falta a autorização de imagem; `_PREVIA` nas prévias
- `saida/legenda.txt` pronta para copiar
- `relatorio.md`: hook, código do banco, fontes, SFX, duração, tamanho e a linha de compliance de cada versão
- `trabalho/V1_quadros.jpg`: folha de contato para conferir rápido

## Primeiro vídeo (passo a passo)

1. **Nova edição** (menu de cima) > **✦ Vídeo Épico** (ou **Vídeo (Reels)**). Escreva o tema e toque em **Criar**.
2. Na aba **Projeto**, **solte os vídeos brutos** no quadro "Solte os vídeos aqui".
3. Cada vídeo vira um cartão com player: **dê play** e toque em **Tirar da edição** no que não quer usar. **Descartar** guarda o arquivo em `_arquivo/bruto` (nada é apagado).
4. No quadro **Próximo passo** (logo abaixo), confira **✦ Vídeo Épico** e toque em **✦ Criar edição automática (3 prévias)**. O app monta tudo e gera as 3 versões em alguns minutos (o andamento aparece na barra de tarefa).
5. Aba **Versões**: assista às 3 prévias.
6. Para mudar alguma coisa, você tem dois caminhos:
   - aba **Edição**, na linha do tempo: arraste para percorrer, dois cliques para pôr efeito, texto ou som;
   - **▦ Storyboard**: responda "4B: troca o título por ...".
7. Gostou? Em **Versões**, aprove a melhor e exporte a final. Ela vai para **Programação**, para postar ou agendar.

## Laboratório viral (aprender e testar formatos)

Menu **🧪 Laboratório viral**. A ideia: cada Reels é um teste de formato; o app mede, compara e decide o próximo.

- **Formatos** (`config/formatos_virais.yaml`): alto contraste, tutorial prático, nega o óbvio, erro comum, mito x verdade, pergunta de paciente, analogia com objeto, bastidor, lista que se monta, reação, história com virada e tendência (só apoio). Base: skills de modelos de Reels e método Lucureau.
- **Testes da semana**: um formato por dia. O app equilibra o que já vence com o que ainda precisa ser testado (amostragem de Thompson) e explora pelo menos um formato novo por semana. "Criar este teste" abre o projeto já com o formato.
- **Placar**: para cada formato e perfil, testes, vitórias (melhor que a mediana do próprio perfil), alcance, envios, salvos, retenção (tempo médio / duração) e seguidores. Alimentado pelas métricas do Instagram e do TikTok.
- **Edição automática**: cada uma das 3 versões testa um formato diferente, com o estilo de edição do formato.
- `python3 -m divine_studio lab [--conta drdanielmendess]` mostra o placar e o plano no terminal.

### Radar viral

O que está viralizando agora no nicho (`config/radar.yaml`). Três fontes:
1. **API oficial do Instagram**: perfis de referência (método 5x3) e hashtags. Botão "Buscar pela API do Instagram" ou `python3 -m divine_studio radar buscar`. A busca por hashtag precisa do login pelo Facebook.
2. **Claude no Chrome**: "Pesquisar com o Claude no Chrome" gera a missão (Instagram ou TikTok). Você cola na extensão, ele navega no seu navegador só olhando, e você cola a resposta em "Colar resultado".
**Pesquisa ao vivo com o Claude no Chrome (Instagram ao lado):**
1. No Divine Studio aberto no Chrome, vá em Laboratório viral > **✦ Pesquisar com o Claude (Instagram ao lado)**.
2. Escreva o tema (opcional) e, se quiser, marque **Incluir o Higgsfield**.
3. Toque em **↗ Abrir ao lado** (o Instagram ou o TikTok abre numa janela na metade direita) e em **Copiar missão**.
4. Cole a missão na extensão do Claude no Chrome. Ele pesquisa só olhando, volta para a aba do Divine Studio, cola tudo no Radar e sugere os 3 melhores para virar roteiro.

Com o Higgsfield marcado, ele sugere efeitos para viralizar no site do Higgsfield, mostra o custo e só gera com o seu ok, dentro do teto de `config/higgsfield.yaml` (`orcamento`: 60 créditos por vídeo, 250 por semana).

3. **Colar à mão**: links com números ("1,2 mi views", "35 mil curtidas").

O app não roda robô no Instagram nem no TikTok: isso viola os termos e pode bloquear a conta. Cada item ganha o formato e "quantas vezes acima do normal do perfil". "Roteiro para a Divine" adapta o formato ao seu tema: ganchos, sequência de gravação, fala para o teleprompter, CTA e legenda. Com a IA ligada, quem escreve é o Claude; sem ela, o app usa o modelo do formato. Sempre passa pelo revisor. "Criar projeto" já sai com `roteiro.md`, a fala no teleprompter e os 3 ganchos nas versões.

### Caixa de entrada (celular e Google Drive)

Solte vídeos em `entrada/` (na pasta do app) ou em **Google Drive > Meu Drive > Divine Studio > Entrada** (com o Google Drive para computador instalado). Com o painel aberto, cada vídeo novo vira um projeto: edição automática, um formato viral por versão, proposta em `trabalho/proposta_viral.md` (com referências do Radar) e o storyboard para você aprovar. O original nunca é apagado nem movido. Pelo terminal: `python3 -m divine_studio entrada`.

### Publicar nas redes e automações

- **Instagram**: "🚀 Publicar agora" na Programação publica o Reels direto do arquivo do Mac (sem link público). Carrossel e foto ainda são publicação assistida.
- **TikTok**: Laboratório viral > TikTok. Crie um app em developers.tiktok.com (Login Kit e Content Posting API), cadastre a URL de retorno `http://127.0.0.1:8765/tiktok/retorno`, cole a chave e o segredo e conecte. Por padrão, o vídeo vai como **rascunho**: chega no app do TikTok e você toca em Publicar. Apps sem auditoria do TikTok só publicam direto como "só eu". Métricas dos vídeos entram no placar.
- **Agendar** (DD/MM HH:MM) e marcar **🤖 postar sozinho**. Com o painel aberto no Mac, a peça é publicada no horário.
- **Travas** (`publicar.pode_publicar`): você ligou "postar sozinho" ou tocou em "Publicar agora"; não é uso interno, TV, prévia nem NAO-POSTAR; autorização de imagem resolvida; revisor de compliance sem erro; perfil conectado.
- **Automações** (`config/automacoes.yaml`, no estilo do Zapier):
  - vídeo novo vira proposta e depois storyboard
  - postar no horário
  - métricas 24 h e 7 dias depois
  - Radar toda segunda
  - webhook para o Zapier ou o Make (cole a URL do "Catch Hook")
  
  Liga e desliga no painel; o histórico mostra o que aconteceu.

## Edição automática pela fala (roteirista)

A "Criar edição automática" transcreve o que você fala e escreve as 3 versões em cima disso: hooks tirados das suas frases,
mensagens na tela no momento exato da fala (`na_fala`), efeitos só onde reforçam o que é dito, legenda do post sobre o assunto.
Com `ANTHROPIC_API_KEY` quem escreve é o Claude; sem ela, regras do app sobre a própria fala. Sem transcrição (falta o
faster-whisper) o painel mostra um alerta: o ⟳ Atualizar instala sozinho. O botão **✦ Pedir a edição ao Claude** copia o pedido
para colar no Claude (app do Mac ou Cowork), do mesmo jeito que você edita no chat.

## Estilo da legenda (como no CapCut)

Aba Edição, botão **Aa Estilo legenda** (ou "Aa estilo da legenda" ao tocar numa legenda da faixa): posição, tamanho, fonte,
cor do texto, cor da palavra-chave, fundo, brilho, CAIXA ALTA e palavras por vez. O quadro ao lado é a legenda real no ponto
da agulha; toque nele para pôr a legenda ali. **Aplicar e salvar** grava no `projeto.yaml` (`legendas: {...}`);
**Usar nos próximos vídeos** vira o padrão da edição automática.

## Storyboard (antes do render)

`python3 -m divine_studio storyboard <pasta>` (ou o botão **▦ Storyboard** no projeto) monta a edição em quadros reais, por cena e momento, sem renderizar nada (segundos). Cada quadro é exatamente o que vai sair naquele instante. Responda na aba Storyboard ou com `--responder`:

- `aprovado` (ou "tudo aprovado, finaliza"): exporta a final.
- `4B: troca o título por "Pele *renovada*"` · `7: tira` · `2A: entra mais cedo` (ou `mais tarde 1s`) · `3: mais longo` · `5B: troca o efeito por flash` · `2: em cima` · `1B: sem som` · `3: troca a fonte`.

Cada mudança guarda o projeto anterior em `trabalho/` e refaz o storyboard. Efeito automático ou do estilo que você tira não volta (`efeitos_evitar`).

## Estilos de edição (`estilo_edicao:` no projeto.yaml)

`divine` (padrão), `editorial`, `glow`, `papel`, `prova`, `telao`, `garrafal`, `revista`, `dividida` (tecnologia em cena), `neon`, `viral16`. Cada um muda a legenda (caixa escura, brilho, fonte), o ritmo, a lista de efeitos automáticos e coloca as peças do estilo. Tudo em `config/estilos.yaml`. Por versão: `versoes: [{nome: V1, estilo_edicao: papel}, ...]`. Seletor "Estilo de edição" na aba Projeto do painel.

Truques novos na linha do tempo: `manchetes`, `zoom_atravessa`, `vertigem`, `tela_verde`, `celular`, `visor`, `recorte_papel`, `interface`, `orbita`, `quebra_moldura`, `rabisco`, `adesivo`, `antes_depois` (só da edição), `profundidade`, `recuo_revela`, `balao`, `mural`, `saiba_mais`, `ticket`, `seta_mao`, `cartela_tempo`. Para recortar a pessoa (tela verde, órbita, recorte de papel), instale `pip3 install mediapipe`; sem ele o app usa uma elipse no centro.

Mais efeitos (06/11/2026, `divine_studio/efeitos_mais.py`):
- **Da referência "24 efeitos":** `ascii`, `capa_revista`, `grade_cards`, `desinstalando`, `deletar_app`, `retro`, `barra_prompt`, `notas_dinheiro`, `conta_gotas`, `palavras_caindo`, `pausado`, `grafico_linha`, `projetor`, `pixel`, `pasteis`, `negativo`, `linha_tempo_edicao`, `capas_reels`, `mural_titulos`, `conquista`, `estudio_edicao`, `pilula_link`, `card_titulo`.
- **Em alta nos apps de edição:** `holofote`, `lupa`, `rastro`, `triptico`, `vhs`, `dupla_exposicao`, `brilhos`, `desfoque_fundo`.

**Linha do tempo estilo CapCut** (aba Edição):
- O vídeo fica em cima, com uma agulha branca fixa no meio.
- Arrastar a linha do tempo percorre o vídeo; enquanto toca, ela anda sozinha.
- Zoom com − / +, ⤢ para ver tudo, ou pinça no trackpad.
- Faixas separadas:
  - **Vídeo:** tira de miniaturas e clipes; toque para aparar, dividir, velocidade e transição.
  - **Texto:** o hook e as mensagens.
  - **Legendas:** a fala em blocos; toque para corrigir o texto, e a correção vale para o vídeo inteiro.
  - **Efeitos:** os seus e os automáticos (tracejados).
  - **Áudio:** sons e voz.
- Dois cliques numa faixa (no iPhone, segure o dedo) põem ali um item daquela faixa.
- Barra de ferramentas embaixo: Dividir, Efeitos, Texto, Legendas, Áudio, Voz, Filtros e Quadro.

**Pôr efeito com um clique:** dois cliques na linha do tempo (no iPhone, segure o dedo) abrem o seletor naquele segundo. O seletor tem categorias (texto, câmera e 3D, transições, cor e filtros, papel e colagem, apps e interface, dados, pessoa recortada, final e CTA) e busca; as categorias ficam em `config/efeitos.yaml`.

Carrossel: método 3C automático (capa até 12 palavras, "toca 2x na tela" no 4º card, convite para o link da bio no último).

## Templates (`template:` no projeto.yaml)

| Template | Para quê | O que muda |
|---|---|---|
| `divine` | Reels e Stories da clínica (padrão) | Suave/glamour: header, hook, CTA antecipado, mensagens, fechamento com logo, endereço, aviso e RT |
| `daniel` | Vídeos do @drdanielmendess | Placas verde-petróleo; cartão com a foto oficial, nome, selo verificado e @ (≈3,5 a 9 s e antes do fim) |
| `george` | Vídeos do Enf. George | Placas navy; selo do tema a partir de 3,3 s; cartão com COREN; placa navy 100% opaca no terço de baixo cobrindo a legenda queimada (a nova vai em cima; `texto_da_fala: ocr` lê a queimada) |
| `tv` | TV 16:9 da clínica | Janela 4:5 com cantoneiras sobre o vídeo desfocado, painel esquerdo com mensagens a cada 4 s, painel direito fixo (`tv: {tratamento, indicacao}`), tela final de 6 s, rodapé com RT; 1 versão, 0,72× e dissolve 0,8 s |
| `react` | Tela dividida | `clipes_referencia` em cima (com `credito` fixo), quem fala embaixo, legenda logo acima da cabeça |
| `pessoal` | Perfil pessoal do Renato | Sem nenhuma marca Divine; Bodoni Moda caixa alta + Great Vibes; traço fino (linha, arco ou moldura, um por versão); sem RT |

Medidas e textos fixos de cada template ficam em `config/templates.yaml`; pessoas (nome, registro, @, foto, cor) em `config/pessoas.yaml`.

## O que a ferramenta faz sozinha

| Etapa | Regra aplicada (fonte: docs/CONHECIMENTO_DIVINE.md) |
|---|---|
| Transcrição | Tempo por palavra (AssemblyAI ou Whisper local), em cache; corrigir palavra em `trabalho/transcricoes/*.editado.json` ou `correcoes:` no projeto |
| Corte limpo | Tira muletas ("hum", "ééé"), a tentativa anterior quando a pessoa recomeça a frase, e encurta pausas acima de 0,9 s para ~0,5 s; corte seco entre trechos do mesmo take, dissolve entre clipes diferentes; `remover_trechos` para o que o automático não pegar |
| Voz | Mede o ruído e escolhe a limpeza: só highpass, leve (redução FFT + compressor), forte (RNNoise) ou ElevenLabs Voice Isolator; loudnorm −16 LUFS na exportação |
| Legenda da fala | Fonte fixa da marca, blocos de até 4 palavras, palavra falada em dourado, fade curto sem piscar, acima do CTA e fora da UI; some no fechamento; passa pelo revisor |
| Mensagens na fala | `na_fala: "frase"` faz a mensagem entrar quando a frase é dita (nunca em cima do hook) |
| Hooks | `hook_id` sozinho usa a frase do banco; `hook: auto` sorteia positivo, curiosidade e negativo fora dos usados por último e guarda a escolha em `trabalho/hooks_sorteados.json` |
| Ingestão | HDR/HLG para SDR (tonemap hable); recorte no formato com foco ajustável; câmera lenta com mescla de quadros; dissolve curto entre clipes; zoom lento "respirando"; leve grade quente e vinheta |
| Modo alta qualidade | Liga sozinho quando a fonte é menor que 1080p: denoise leve, upscale Lanczos, nitidez, intermediário crf 13 e final HEVC (hvc1) |
| Marca | Logo oficial (trevo PNG; SVG como reserva) no topo em todo quadro e empilhado no fechamento; nunca "Divine Medical Spa" em texto comum |
| Texto | `*palavra*` vira destaque dourado; `/` quebra linha; entra com fade e deslize lento, sai com fade; tempo de leitura automático; escurecimento suave atrás; área segura do Instagram |
| Fontes | 3 combinações diferentes por vídeo, evitando as 6 últimas usadas (config/historico.yaml) |
| SFX | Um som leve na abertura, um whoosh bem baixo na troca entre clipes diferentes (no máximo 3, longe um do outro) e um no fechamento; nunca o mesmo som duas vezes na versão, até 4 famílias e 1 impacto por vídeo, variações fora das usadas por último; sem ping a cada texto |
| Trilha | Lounge original sintetizada (84 bpm), entrada gradual, ducking automático sob a fala |
| Fechamento | 2,6 s: logo empilhado, frase, pill de CTA, endereço oficial, aviso de resultados e RT; escurece para o loop |
| Efeitos EC/EV | 21 módulos na versão suave (camadas, letra a letra, riscado, digitando, checklist, contador, linha do tempo, círculo + spoiler, notificação, artigo, tweet, pergunta, chat, gráfico, zoom digital, PiP, cortina, filme, vidro, texto atrás da pessoa); `efeitos:` no projeto ou na versão, por `tipo` ou `codigo` (EC06, EV17...); no máximo um a cada 1,5 s, o anterior sai quando o próximo entra |
| Pacote | Uma pasta por peça em `projetos/<projeto>-pacote/NN_categoria/`, com duração alvo por frases inteiras da fala (ou o miolo dos clipes), hooks sorteados sem repetir entre peças e legenda própria |
| Legenda do post | Gancho na 1ª linha, CTA antecipado, corpo corrido, CTA final com WhatsApp e endereço, aviso, RT e 8 a 12 hashtags (config/legenda.yaml); passa pelo revisor |
| Registro | Ao exportar a final: `docs/INDICE_VIDEOS_EDITADOS.md`, histórico de fontes e SFX no `docs/BANCO_HOOKS.md` (com a sugestão do próximo) e linha nova no `docs/MAPA_DO_REPOSITORIO.md` |
| Revisão viral | Nota de 0 a 10 por versão (hook, retenção, leitura, áudio, glamour, compliance) com dicas no `relatorio.md` |
| Compliance | Bloqueia antes e depois fora do uso interno, "Dr. George", marca Divine no template pessoal, música de fora sem licença, percentual, promessa, prazo garantido, comparação, medicamento, "implante hormonal", "nutrólogo" e "comenta PALAVRA"; avisa travessão, numeração, antes e depois e linguagem promocional; exige aviso e RT na legenda |
| Exportação | Direto dos quadros compostos, numa codificação só: x264 slow, tune film, aq-mode=3, crf 17 (no Mac, o codificador de hardware); áudio em -14 LUFS (-16 na TV); ajusta o tamanho em 2 passes se passar de 30 MB |

## Arquivos

- `divine_studio/`: código (cli, ingest, transcricao, corte, voz, legendas, hooks, templates/divine, text, brand, compositor, render, acelera, audio, exportar, compliance, rodizio)
- `config/`: tudo que é regra fica aqui, em YAML (marca, fontes, sfx, exportacao, compliance, preferencias, historico)
- `tests/`: `python3 -m pytest tests -q`

## Roteiro das próximas fases

1. **Fase 2 (feita em 28/10/2026)**: transcrição com tempo por palavra, corte limpo, limpeza de voz, legenda da fala palavra a palavra, mensagens sincronizadas com a fala, sorteio e cadastro de hooks, SFX de transição com limite de famílias.
2. **Fase 3 (feita em 28/10/2026)**: templates Daniel, George (com OCR da legenda queimada), TV, React e Pessoal; revisor ampliado e nota de revisão viral.
3. **Fase 4 (feita em 28/10/2026)**: efeitos EC/EV (21 módulos; os sem módulo estão marcados em `config/efeitos.yaml`), recorte da pessoa opcional (mediapipe ou rembg), pacote por categorias, legenda do post e registro automático.
4. **Fase 5 (feita em 28/10/2026)**: painel web local (arrastar vídeos, revisar, comparar as versões lado a lado, aprovar) e `README.md`.

### Próximos passos sugeridos
- Rodar cada template num vídeo real no Mac e comparar com as referências aprovadas (TV "CO2 em manchas senis", Reels lipedema suave, Reels do George, Endolaser); ajustar medidas em `config/templates.yaml`.
- Colocar as fotos oficiais em `assets/pessoas/` e o logo PNG oficial na raiz.
- Efeitos ainda sem módulo (marcados em `config/efeitos.yaml`): órbita de cards, parede de imagens, quebra de moldura, vertigem e similares.
