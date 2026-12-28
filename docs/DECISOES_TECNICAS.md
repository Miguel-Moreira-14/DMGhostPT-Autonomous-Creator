# Decisões técnicas

1. Manter o desktop 1.2 como base. O catálogo SQLite, o editor e as configurações existentes continuam a ser a referência. Os adaptadores permitem substituir funções no pipeline. A captura e a biblioteca conservam as suas interfaces próprias.
2. Ler resultados externos em modo de comparação. Um score de outra aplicação não é comparável diretamente ao score interno. Nenhum motor externo foi promovido ou instalado.
3. Separar vision e language. As chamadas de imagem e transcrição são locais. A opção cloud para títulos vem desligada e permite apenas categoria controlada e idioma. Configurar apenas servidores locais de confiança sem encaminhamento externo. O diagnóstico de disponibilidade não prova privacidade nem qualidade de inferência.
4. Preservar a revisão humana. A preparação gera título, descrição e hashtags nos dois idiomas. Traduções de legendas dependem do LLM local. Falhas ficam no log. O estilo de voz orienta títulos locais e não sintetiza voz. TikTok e Shorts partilham a versão vertical. Twitch usa a horizontal.
5. Conservar o ficheiro original e as versões .dmgclip. Rever o pacote local antes de publicar manualmente. Os caminhos privados do manifesto não se destinam às plataformas. Alterações posteriores à aprovação exigem nova conferência.
6. Manter valores de referência em GB de 250 para gravações, 90 para exports, 90 para modelos e 40 para cache, com 10 para dados e 20 de reserva. Os orçamentos são configuráveis. A reserva impede iniciar trabalho com espaço insuficiente. Não apagar originais. A limpeza de cache existente exige ação explícita.
7. Não libertar instalador durante a avaliação. A base v2 exige cópia isolada para reversão. A instalação de utilização diária continua intacta.
