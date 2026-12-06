# Identidade visual Divine: Liquid Glass (novembro de 2026)

Resumo do "Portfólio de Identidade Visual · Liquid Glass" (Divine Medical Spa · Dr. Daniel Mendes). As regras que o
app aplica sozinho ficam em `config/identidade.yaml` (seção `liquid_glass`); o modelo de Stories é
`python3 -m divine_studio stories-glass <stories.yaml>` (exemplo em `docs/exemplos/stories_liquid_glass_rodada10.yaml`).

## Conceito
Ouro líquido, vidro temperado e diamantes sobre preto profundo. Cada peça parece campanha de joalheria: elegante,
cinematográfica e com padrão de clínica high ticket. Palavras: gold, diamond, tempered glass, liquid, high standard,
aesthetic.
- **Sempre**: centro escuro livre para o texto, elementos 3D só nos cantos, pequenas variações a cada peça, nunca
  igual duas vezes seguidas.
- **Nunca**: rococó com ornamento demais, minimalista chapado com cara de modelo pronto, ou dourado em excesso que
  deixa a peça perdida.

## Paleta
O dourado entra como destaque, nunca como fundo inteiro.
- Versão escura: preto puro #000000 (fundos), preto quente #12110F (base Divine), champanhe claro #ECDEB2 (brilho,
  aro), dourado Divine #CCBD91 (palavra-chave), ouro antigo #B8A169 (logo, linhas), off-white #F8F6F0 (texto).
- Versão clara: marfim #FBF7EE (fundo), grafite quente #261F18 (texto), ouro escuro #C49C46 a #70521A (palavra-chave
  em degradê), bronze #8A6826 (fecho itálico). Sem brilho de bloom.
- As duas versões estão em teste A/B nos Stories; a que performar melhor vira a principal.

## Tipografia: três vozes, nunca tudo no mesmo peso
- **Frase** (Poppins Light): branca, leve, conversa com a paciente.
- **Palavra-chave** (Poppins Bold): CAIXA ALTA, dourado em degradê com brilho. Uma ou duas palavras.
- **Fecho** (Lora itálico): dourado claro, fecha a ideia com elegância.
- Títulos de vídeo: caixa alta + cursiva fina, no máximo 2 fontes (Vogue: Bodoni Moda + Great Vibes; Coroa: Cinzel +
  Great Vibes; Revista: Playfair Black + itálico).
- Exceção da legenda da fala (06/12/2026): sobre o vídeo em movimento, a frase sai em Poppins Medium, por leitura, e a
  PALAVRA-CHAVE em Poppins Bold caixa alta, em ouro chapado com brilho (sem degradê, que some em tela pequena). Nas
  artes paradas (Stories, carrossel, post, Editar foto) vale a regra acima, com a frase em Poppins Light.

## Logo e assinatura
- Sempre a logomarca oficial em alta (pasta Logos Divine HD). Horizontal no topo das peças, empilhada no fechamento,
  trevo sozinho em selos e portas. "Divine Medical Spa" sempre como logomarca, nunca em texto comum.
- Perfil do Dr. Daniel: avatar redondo com aro dourado, rosto centralizado e testa inteira, nome e @drdanielmendess.

## Banco de fundos (assets/fundos)
Joalheria em 3D com centro livre para o texto, gerados no Canva com IA (ao publicar, marcar "Feito com IA"): ondas,
esferas, diamantes, splash, lâminas, seda, prisma, gotas, fitas (escuros), claro ouro e claro esferas (claros) e
tv_ondas (16:9 para TV e capas). Cada post usa um fundo diferente do anterior. Receita para novos: fundo preto puro,
ouro líquido, vidro temperado, diamantes ou pérolas nos cantos, reflexos dourados suaves, centro escuro vazio, render
3D realista, estética de anúncio de joalheria, sem texto e sem pessoas.

## Cartão de vidro líquido: o coração de cada post, Stories e capa
- Vidro que refrata o fundo: fundo ampliado e desfocado por trás, tinta escura quente, luz no topo.
- Aro luminoso duplo: brilho em gradiente angular, filete dourado interno e brilhos especulares nos cantos.
- Cabeçalho tipo tweet: avatar redondo com aro dourado, nome e @ pequenos.
- Pouco texto: uma pergunta ou frase de identificação e uma resposta direta. A explicação vai na legenda.
- Formatos: Stories 1080x1920, Feed 1080x1350 e 1080x1080, capas de Reels.
- Versão clara: cartão de vidro fosco branco, frase em grafite quente, palavra-chave em ouro escuro com degradê e fecho
  em bronze itálico.

## Vídeos e Reels: cinematográfico, nunca exagerado
- Abertura suave: texto entra com fade ou deslize lento, transições em dissolve. Nada de slam, tremor ou flash forte.
- Reels requintados, Stories crus: menos elementos gráficos, mais recursos de câmera e aproximação. Um zoom por vídeo,
  no máximo.
- Placas em vidro fosco acima da cabeça ou na lateral livre, nunca sobre rosto ou corpo. Respeitar as zonas seguras.
- Som discreto: efeitos baixos e variados, bem abaixo da trilha. Cor original da gravação, sem filtro.
- Sempre 3 versões, cada uma com um gancho de abertura diferente.
- Formatos: Reels 1080x1920, TV da clínica 1920x1080, capas com foto bonita e boca fechada.

## Texto, conversão e compliance
- Escrita: sem travessões, toda linha começa com letra maiúscula, pouco texto na arte. Primeira linha da legenda gera
  identificação. Stories nunca citam a legenda. Endereço sempre "Av. Paulista 1636 · Ao lado do MASP".
- Conversão: CTA acolhedor ("Agende sua avaliação" para procedimentos, "Agende sua sessão" para tecnologias).
  Primeiro comentário fixado em todo post levando ao WhatsApp (11) 94200-9282 ou ao direct. Nunca pedir para comentar
  uma palavra. Captação: dor da paciente, raciocínio clínico, convite para a consulta.
- Compliance: CFM sem promessa de resultado, percentual ou prazo garantido, sem antes e depois de pacientes. Anvisa
  sem nome de medicamento ("terapia com injetáveis" no lugar de soroterapia). Sempre "Resultados variam de pessoa para
  pessoa". RT: Dr. Daniel Sampaio Mendes, CRM/SP 186.470.
