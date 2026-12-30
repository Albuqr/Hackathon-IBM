// Dash Brasil — abrigos de proteção na página do admin (ADR 0011): regras puras sobre a lista de
// GET /admin/sensiveis ({ pendentes, aprovados, sem_regional }), sem DOM.

// A etapa "Abrigos de proteção" entra na rotina quando há par esperando aprovação ou aprovado com endereço alterado
// ainda não conferido ("Manter aprovação" apaga o alerta até a próxima mudança). Trava o "Continuar" da etapa: por isso
// o abrigo sem Regional (sem_regional) não conta aqui, porque nele não há o que aprovar.
export const pedeAtencao = (sensiveis) =>
  sensiveis.pendentes.length > 0 || sensiveis.aprovados.some((p) => p.endereco_alterado_em);

// Abrigo de proteção em município sem Regional confirmado, com Urgente ou Precisa: só o admin vê as necessidades
// dele (ADR 0011), e a etapa entra na rotina para ele olhar, sem travar o "Continuar".
export const semRegionalPedeOlhar = (sensiveis) =>
  (sensiveis.sem_regional ?? []).some((p) => p.necessidades.some((n) => n.status === "urgente" || n.status === "precisa"));
