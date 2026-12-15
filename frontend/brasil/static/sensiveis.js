// Dash Brasil — abrigos de proteção na página do admin (ADR 0011): regras puras sobre a lista de
// GET /admin/sensiveis ({ pendentes, aprovados }), sem DOM.

// A etapa "Abrigos de proteção" entra na rotina quando há par esperando aprovação ou aprovado com endereço alterado
// ainda não conferido ("Manter aprovação" apaga o alerta até a próxima mudança).
export const pedeAtencao = (sensiveis) =>
  sensiveis.pendentes.length > 0 || sensiveis.aprovados.some((p) => p.endereco_alterado_em);
