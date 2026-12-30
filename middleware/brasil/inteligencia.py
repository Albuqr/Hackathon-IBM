"""Rotas de IA, notícias, matching e notificações do Dash Brasil (FR-024–FR-035)."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import assistentes, db, ingestao, ingestao_externa, noticias, notificacoes, orquestracao
from .acesso import Acesso
from .config import Config


class Verificacao(BaseModel):
    acao: str
    severity: float | None = Field(None, ge=1, le=5)


class Chat(BaseModel):
    mensagem: str = Field(min_length=1, max_length=2000)
    crisis_id: str | None = None


class Notificar(BaseModel):
    limite: int = Field(10, ge=1, le=100)


# sem o Gestor Regional, pendente ou confirmado (ADR 0010); a mesma lista de frontend/brasil PAPEIS_DAS_PREVISOES
PAPEIS_DAS_PREVISOES = ("volunteer", "org", "admin", "gestor_abrigo")


def criar_router(cfg: Config, acesso: Acesso) -> APIRouter:
    r = APIRouter()
    admin = acesso.exige("admin")
    ong_ou_admin = acesso.exige("org", "admin")

    def resposta(res: orquestracao.Resposta) -> dict:
        return {"texto": res.texto, "dados": res.dados, "provedor": res.provedor, "avisos": res.avisos}

    # ── ingestão pelo orquestrador (FR-027, FR-028) ───────────────────
    @r.post("/ingestao")
    def disparar_ingestao(u: dict = Depends(admin)):
        res = orquestracao.executar(cfg, "brasil_orchestrator", "Colete as crises do Brasil e salve no banco do Dash Brasil.")
        rel = res.dados if isinstance(res.dados, dict) and "fontes" in res.dados else {"fontes": {}, "gravadas": 0, "segundos": 0}
        return {**rel, "texto": res.texto, "provedor": res.provedor, "avisos": res.avisos}

    @r.post("/eventos", dependencies=[Depends(ingestao_externa.exige_token)])
    def salvar_eventos(eventos: ingestao_externa.Eventos):
        """Orquestrador externo (hoje a ferramenta br_salvar_eventos no watsonx), com o token da ingestão."""
        agora = datetime.now(timezone.utc)
        por_fonte = ingestao_externa.preparar(eventos, agora)
        return ingestao.executar(cfg, fontes={k: (lambda v=v: v) for k, v in por_fonte.items()}, agora=agora,
                                 expirar_ausentes=False)

    # ── verificação de crises de notícia (FR-025) ─────────────────────
    @r.get("/crises/nao-verificadas")
    def nao_verificadas(u: dict = Depends(admin)):
        conn = db.conectar(cfg)
        try:
            return [dict(x) for x in conn.execute(
                """SELECT id, title, severity, crisis_type, uf, municipio_ibge, link_fonte, visto_em, expira_em
                   FROM vista_crises WHERE verificacao='nao_verificada' AND (expira_em IS NULL OR expira_em > ?)
                   ORDER BY visto_em DESC""", (datetime.now(timezone.utc).isoformat(timespec="seconds"),))]
        finally:
            conn.close()

    @r.put("/crises/{crisis_id:path}/verificacao")
    def verificar(crisis_id: str, v: Verificacao, u: dict = Depends(admin)):
        if v.acao not in ("confirmar", "descartar"):
            raise HTTPException(422, "Ação inválida; use confirmar ou descartar")
        conn = db.conectar(cfg)
        try:
            c = conn.execute("SELECT verificacao, visto_em FROM crises WHERE id=?", (crisis_id,)).fetchone()
            if not c:
                raise HTTPException(404, "Crise não encontrada")
            if v.acao == "confirmar":  # sai do mapa VALIDADE depois da última visita da fonte; cada visita renova (item 15)
                agora = datetime.now(timezone.utc)
                expira = ingestao.iso(ingestao.utc(c["visto_em"], agora) + noticias.VALIDADE)
                conn.execute("UPDATE crises SET verificacao='verificada', expira_em=?, severity=COALESCE(?, severity) WHERE id=?",
                             (expira, v.severity, crisis_id))
            else:
                conn.execute("UPDATE crises SET verificacao='descartada' WHERE id=?", (crisis_id,))
            conn.commit()
            return dict(conn.execute("SELECT id, verificacao, severity, expira_em FROM crises WHERE id=?", (crisis_id,)).fetchone())
        finally:
            conn.close()

    # ── chat (FR-030, FR-031) ─────────────────────────────────────────
    @r.post("/chat")
    def chat(c: Chat, u: dict = Depends(acesso.exige("volunteer", "org"))):
        p = u["role"]
        if p == "volunteer":
            ctx = {"recomendacoes": assistentes.recomendar(cfg, u["id"])}
            return resposta(orquestracao.executar(cfg, "volunteer_agent", c.mensagem, ctx))
        if p == "org":
            if not c.crisis_id:
                return {"texto": assistentes.texto_plano({}), "dados": {}, "provedor": "local", "avisos": []}
            ctx = {"plano": assistentes.plano_campanha(cfg, c.crisis_id)}
            return resposta(orquestracao.executar(cfg, "assistant_agent", c.mensagem, ctx))
        raise HTTPException(403, "O chat é para voluntários e ONGs")

    # ── matching e notificações (FR-032, FR-035) ─────────────────────
    @r.get("/crises/{crisis_id:path}/matching")
    def ver_matching(crisis_id: str, limite: int = 20, habilidades: str = "", u: dict = Depends(ong_ou_admin)):
        """`habilidades` (separadas por vírgula) troca as do tipo da crise pelas do plano da campanha."""
        habs = [h.strip() for h in habilidades.split(",") if h.strip()]
        return assistentes.matching(cfg, crisis_id, min(limite, 100), habilidades=habs or None)

    @r.get("/crises/{crisis_id:path}/plano")
    def plano(crisis_id: str, u: dict = Depends(ong_ou_admin)):
        """Plano sugerido (regras do assistente) e quem já atua na crise, para o popup e a nova campanha."""
        p = assistentes.plano_campanha(cfg, crisis_id)
        if not p:
            raise HTTPException(404, "Crise não encontrada")
        conn = db.conectar(cfg)
        try:
            ativas = conn.execute("SELECT id, title, org_id FROM campaigns WHERE crisis_id=? AND status='active'", (crisis_id,)).fetchall()
            assoc = ingestao.associados(conn, crisis_id)
        finally:
            conn.close()
        minha = next(({"id": c["id"], "title": c["title"]} for c in ativas if c["org_id"] == u["id"]), None)
        return p | {"campanhas_ativas": len(ativas), "minha_campanha": minha,
                    "voluntarios_na_crise": assoc["voluntarios"], "ongs_na_crise": assoc["ongs"]}

    @r.post("/crises/{crisis_id:path}/notificar")
    def notificar(crisis_id: str, n: Notificar, u: dict = Depends(ong_ou_admin)):
        conn = db.conectar(cfg)
        try:
            crise = conn.execute("SELECT * FROM crises WHERE id=?", (crisis_id,)).fetchone()
        finally:
            conn.close()
        if not crise:
            raise HTTPException(404, "Crise não encontrada")
        matches = assistentes.matching(cfg, crisis_id, n.limite)
        return {"matches": len(matches), **notificacoes.notificar(cfg, dict(crise), matches)}

    @r.get("/notificacoes")
    def fila(u: dict = Depends(admin)):
        return notificacoes.pendentes(cfg)

    # ── otimização e previsões (FR-033, FR-034) ──────────────────────
    @r.get("/distribuicao")
    def distribuicao(u: dict = Depends(ong_ou_admin)):  # a ONG usa as lacunas no filtro "onde falta gente"
        return assistentes.distribuicao(cfg)

    @r.get("/previsoes")
    def previsoes(u: dict = Depends(acesso.exige(*PAPEIS_DAS_PREVISOES))):
        ctx = {"previsoes": assistentes.previsoes(cfg)}
        return resposta(orquestracao.executar(cfg, "prediction_agent", "Quais municípios têm risco de nova crise nos próximos 7–30 dias?", ctx))

    return r
