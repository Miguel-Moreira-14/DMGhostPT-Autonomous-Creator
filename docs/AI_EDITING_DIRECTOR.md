# AI Editing Director | Ensaio local de 31/12/2026 às 17h46

O módulo experimental usa o projeto aprovado pelo Highlight Director. A seleção, o HUD, a transcrição, as margens dos cortes e o perfil de captura ficam intactos. Executar na pasta realtime_observer com o ambiente local do Creator, FFmpeg e Segoe UI Bold do Windows.

```powershell
python editing_director.py <pasta-de-A> <pasta-nova> --strength normal
```

A pasta de A contém Director.dmgclip e plan.json. O original Aitum tem de continuar acessível. Usar apenas esta composição vertical a 60 fps, com webcam nos primeiros 608 px e jogo nos 1312 px restantes. A resolução por si só não identifica a cena. O jogador está à direita e o pivô do zoom foi calibrado para esse lugar. Outros layouts exigem validação.

- Intensidades leve, normal e forte. O plano por corte fica em editing.json. Para reproduzir a edição usar o mesmo A e uma pasta de saída nova com `--reuse caminho/editing.json`. O plano guardado prevalece sobre a intensidade.
- Visual.dmgclip mantém cortes, camadas e legendas editáveis. O editor normal não aplica os efeitos do ficheiro lateral, o ducking por palavra ou as opções de renderização experimentais numa reexportação. Alterar cortes exige recalcular o plano.
- Música opcional com `--music ficheiro.wav` a 9%. A envolvente reduz a cama para 28% do nível escolhido durante palavras da pista 2, com 100 ms de antecipação e 350 ms de saída. A pista 3 não aciona a redução. Erros de transcrição ou contaminação do microfone podem afetar a decisão. A mistura original não é reconstruída.
- `--effect ficheiro.wav` usa um acento local de até 600 ms a 12% nas séries, equipa eliminada e vitória. Ambas as opções ficam desligadas em B. Teste separado de ambas com ruído sintético num excerto real de 3,6 s, três pistas e zero avisos. Teste FFmpeg da envolvente com sinal constante 0,25 → 0,07 → 0,25.

## Critérios

Amostragem a 5 Hz das diferenças de luminância na webcam e no centro do jogo. Movimento acima da mediana perto de palavras do microfone sugere reação, sem inferir emoções. Pode confundir iluminação ou movimento de fundo com uma reação. Em combate rápido ou com muito movimento, manter o enquadramento. Para combates prolongados ou importantes reduzir brevemente a luminosidade da webcam. Duplas, triplas e quádruplas usam um único grafismo ciano sobre fundo escuro no lado livre da webcam. Vitória conserva o título existente. A legenda branca com realce violeta é a de A.

Não há recorte do jogo. Ampliar uma região do jogo, mudar a proporção ou deslocar a webcam nesta composição achatada pode ocultar o HUD ou revelar áreas sem imagem. Não foram implementados esses modos. Mantêm-se velocidade 1× e cortes diretos com as rampas de áudio existentes. Não há retiming de fala, repetição, câmara lenta ou transição visual adicional. Não há opção nova no dashboard.

## Comparação

A corresponde a 12a6ba3897d9cd88. B usa exatamente os mesmos 15 segmentos, incluindo a dupla e o desfecho. A contagem vem da validação anterior de A, incluindo a sexta kill inferida pela dupla. Não é uma segunda deteção independente.

Três aproximações à webcam (31,78 s, 79,14 s e 98,90 s), duas reduções discretas de destaque da webcam sem texto e duas com grafismos (54,78 s e 114,45 s). Oito sequências sem tratamento adicional. As aproximações mostram melhor o rosto mas nem todas correspondem a reações expressivas. O grafismo de dupla reforça uma indicação que já existe no jogo. Rever se essa repetição compensa. A cadência dos cortes permanece igual.

B final (Visual-3) com SHA-256 db96332c8cad12768603efff579e0b0728934e18779e35aae8e7b6583939a90c. 1080 × 1920 a 60 fps, 128,067 s. As três pistas AAC extraídas em ADTS têm hashes iguais entre A e B. SRT idêntico. Zero fotogramas escuros nas amostras das 14 junções. Nas 16 amostras do jogo (14 kills, marcador e vitória) a diferença média absoluta máxima em RGB reduzido a 216 × 384 foi 1,14 em 255. Isto não valida a precisão das palavras ou a sincronia original da captura. 177 testes passaram. Sem ativação automática ou publicação.
