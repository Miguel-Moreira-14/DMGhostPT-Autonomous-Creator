# Áudio e sincronização

Cada MP4 contém uma pista AAC estéreo. Não há faixas independentes de jogo e microfone. FFmpeg descodificou o original para 42 705 920 pares de amostras PCM de 16 bits a 48 kHz. RMS esquerdo e direito de −23,62 dBFS. Correlação de 0,9994 por amostragem de um par a cada 20. Extremos −23146 e +24464 sem saturação digital observada. Não é possível atribuir com segurança uma reação ao jogador por estes dados. Sem transcrição ou identificação de voz.

## Corte

O primeiro pacote AAC da segunda parte corresponde a 443,968 s na fonte e tem PTS local −32 ms, com descarte inicial de 1536 amostras. O áudio da primeira parte começa em 12 ms e o vídeo em 33,33 ms. O último pacote áudio indica descarte de 576 amostras. Os PTS AAC avançam 21,333 ms por pacote.

Descodificadas isoladamente, as partes produzem 21 310 912 e 21 393 920 pares. Retirando 1024 pares iniciais, toda a primeira coincide com o início do original. Sobram 21 309 888 pares úteis até ao corte previsto em 21 312 000. Faltam 2112 pares (44 ms) nessa comparação. A segunda alinha aos 444 s em janelas internas mas não é idêntica amostra a amostra. Não concatenar PCM diretamente. No original a diferença nominal entre durações de vídeo e áudio é 26,33 ms. Não houve teste labial nem medição do desfasamento OBS/Aitum.

## Intensidade

RMS de ambos os canais em blocos de 100 ms. Mediana −23,93 dBFS, percentil 99 −19,45. Picos separados por mais de 10 s incluem 02:25,9 (−10,2), 01:53 (−17,0), 09:58,4 (−17,5), 06:13,4 (−18,5), 10:42,8 (−18,6), 13:31,2 (−18,6), 14:30,9 (−18,7) e 13:07,8 (−19,2). O mais alto antecede a primeira kill em mais de dois minutos. Usar energia relativa para contexto e procura de reações, nunca para confirmar uma eliminação.
