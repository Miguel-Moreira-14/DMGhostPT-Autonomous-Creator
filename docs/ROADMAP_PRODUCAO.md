# Caminho para produção

Branch de trabalho `integration/autonomous-creator-production`. Consultar o [estado](ESTADO_IMPLEMENTACAO.md), a [arquitetura](ARQUITETURA_PRODUCAO.md) e as [decisões](DECISOES_TECNICAS.md).

| Prioridade | Etapa seguinte | Critério de passagem |
|---|---|---|
| P0 | A e E, recuperação | Ensaiar a migração de uma cópia representativa, verificar rollback, reinício com trabalhos reais e interrupção durante escrita. Validar o perfil persistido numa retoma longa com alteração de configurações |
| P0 | B e C, seleção | Obter VODs anotados com consentimento e comparar Clipper e Auto Video Editor com a referência. Determinar falsos positivos e negativos por classe, WER e custo por hora antes da escolha |
| P0 | D e F, integridade | Rever manualmente imagens, enquadramento, texto e áudio. Validar recursos externos, revisão de pacotes antigos e edições após aprovação. Confirmar perdas no intercâmbio OTIO antes de aceitar Wabcut |
| P0 | G, distribuição | Fechar [licenças](MATRIZ_LICENCAS.md), repetir testes com dependências fixadas, testar arranque e atualização numa máquina limpa e concluir [regressão](PLANO_TESTES_REGRESSAO.md) |
| P1 | C e G, desempenho | Medir tempos, RAM e VRAM com jogo ativo. Confirmar pesos e dispositivo reais por motor na [matriz](MATRIZ_COMPATIBILIDADE_HARDWARE.md). Testar limites e falhas longas |
| P1 | E, operação prolongada | Medir crescimento do histórico, uso da cache, reserva em volumes diferentes e tempos de atualização do painel |
| P2 | F, plataformas | Qualquer envio futuro exige decisão específica, APIs oficiais e autorização. Manter aprovação humana |

A [auditoria dos candidatos](AUDITORIA_MOTORES_EXTERNOS.md) fixa as fontes. O [guia da sessão de validação com VODs reais](GUIA_SESSAO_TESTES_REAIS.md) prepara a recolha de referência, comparação e revisão visual sem depender de alterações à instalação. A publicação de uma versão de instalação fica suspensa até haver evidência para as prioridades P0.
