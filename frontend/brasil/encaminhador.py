"""Encaminhador: a única porta do navegador para a API do Brasil (FR-023, ADR 0004).

O navegador manda POST /brasil/acao/<nome> com {"p": parâmetros do caminho, "q": consulta, "corpo": JSON}.
A tabela POLITICA diz, para cada ação, o método, o caminho na API, quem pode e o tempo limite.
`{eu}` no caminho é sempre o usuário da sessão; a identidade vai em cabeçalho, nunca no corpo.
Ação fora da tabela ou perfil errado → 403 sem chamar a API. A API confere de novo (papel e dono).
"""
import re
from typing import NamedTuple
from urllib.parse import quote

# Todos os papéis com login; do Gestor Regional, a API ainda recusa o pendente (ADR 0010)
TODOS = ("volunteer", "org", "admin", "gestor_abrigo", "gestor_regional")
# Quem confirma um Gestor Regional e cadastra os gestores (ADR 0025): igual a middleware/brasil/acesso.QUEM_CONFIRMA_REGIONAL (um teste compara)
QUEM_CONFIRMA_REGIONAL = ("admin",)
GEREM_CENTROS = ("gestor_regional", "admin")  # centros de distribuição (ADR 0013)
# estoque e recebimento: o gestor no próprio abrigo, Regional e admin só em centros; a API confere o lugar
GEREM_LUGAR = ("gestor_abrigo", *GEREM_CENTROS)


class Regra(NamedTuple):
    metodo: str
    caminho: str
    papeis: tuple
    timeout: int = 30


POLITICA: dict[str, Regra] = {
    # mapa e crises
    "crises": Regra("GET", "/crises", TODOS),
    "status_coleta": Regra("GET", "/ingestao/status", ("admin",)),
    "inscrever": Regra("POST", "/crises/{crisis_id}/inscrever", ("volunteer", "org")),
    "cancelar": Regra("POST", "/crises/{crisis_id}/cancelar", ("volunteer", "org")),
    "minhas_inscricoes": Regra("GET", "/usuarios/{eu}/inscricoes", ("volunteer", "org")),
    # perfil e chat
    "salvar_perfil": Regra("PUT", "/usuarios/{eu}", ("volunteer", "org")),
    "chat": Regra("POST", "/chat", ("volunteer", "org"), 120),
    # voluntário: convites
    "meus_convites": Regra("GET", "/voluntario/{eu}/campanhas", ("volunteer",)),
    "responder_convite": Regra("PUT", "/convites/{cv_id}", ("volunteer",)),
    # ONG: campanhas
    "criar_campanha": Regra("POST", "/campanhas", ("org",)),
    "editar_campanha": Regra("PUT", "/campanhas/{cid}", ("org",)),
    "voluntarios_campanha": Regra("GET", "/campanhas/{cid}/voluntarios", ("org",)),
    "adicionar_voluntario": Regra("POST", "/campanhas/{cid}/voluntarios", ("org",)),
    "remover_voluntario": Regra("DELETE", "/campanhas/{cid}/voluntarios/{vid}", ("org",)),
    "voluntarios_disponiveis": Regra("GET", "/voluntarios/disponiveis", ("org",)),
    "matching": Regra("GET", "/crises/{crisis_id}/matching", ("org", "admin"), 60),
    "notificar": Regra("POST", "/crises/{crisis_id}/notificar", ("org", "admin"), 60),
    "plano": Regra("GET", "/crises/{crisis_id}/plano", ("org", "admin")),
    "campanhas_ong": Regra("GET", "/campanhas", ("org",)),
    "situacao": Regra("GET", "/campanhas/{cid}/situacao", ("org",), 60),
    "convidar": Regra("POST", "/campanhas/{cid}/convites", ("org",), 60),
    "previa_convite": Regra("POST", "/convites/previa", ("org",)),
    # admin
    "atualizar_dados": Regra("POST", "/ingestao", ("admin",), 300),
    # fontes de dados (ADR 0028); testar uma fonte lenta pode levar mais de um minuto
    "fontes": Regra("GET", "/admin/fontes", ("admin",)),
    "previa_fonte": Regra("POST", "/admin/fontes/previa", ("admin",), 60),
    "criar_fonte": Regra("POST", "/admin/fontes", ("admin",), 60),
    "testar_fonte": Regra("POST", "/admin/fontes/{fonte}/testar", ("admin",), 150),
    "estado_fonte": Regra("PUT", "/admin/fontes/{fonte}", ("admin",)),
    "remover_fonte": Regra("DELETE", "/admin/fontes/{fonte}", ("admin",)),
    "nao_verificadas": Regra("GET", "/crises/nao-verificadas", ("admin",)),
    "verificar": Regra("PUT", "/crises/{crisis_id}/verificacao", ("admin",)),
    "distribuicao": Regra("GET", "/distribuicao", ("org", "admin"), 60),
    "notificacoes": Regra("GET", "/notificacoes", ("admin",)),
    # gestor de abrigo (ADR 0005)
    "meus_abrigos": Regra("GET", "/abrigos", ("gestor_abrigo",)),
    "criar_abrigo": Regra("POST", "/abrigos", ("gestor_abrigo",)),
    "municipio_abrigo": Regra("GET", "/abrigos/municipio", ("gestor_abrigo",)),
    "abrigo": Regra("GET", "/abrigos/{abrigo_id}", ("gestor_abrigo",)),
    "editar_abrigo": Regra("PUT", "/abrigos/{abrigo_id}", ("gestor_abrigo",)),
    "mapa_abrigo": Regra("GET", "/abrigos/{abrigo_id}/mapa", ("gestor_abrigo",)),
    "dev_verificar_abrigo": Regra("POST", "/dev/abrigos/{abrigo_id}/verificar", ("gestor_abrigo",)),
    # estoque e necessidades do abrigo (ADR 0019) e do centro (ADR 0013)
    "grupos_itens": Regra("GET", "/itens/grupos", GEREM_LUGAR),
    "criar_item": Regra("POST", "/itens", GEREM_LUGAR),
    "estoque_abrigo": Regra("GET", "/abrigos/{abrigo_id}/estoque", GEREM_LUGAR),
    "contar_item": Regra("PUT", "/abrigos/{abrigo_id}/estoque/{item_id}/contagem", GEREM_LUGAR),
    "marcar_item": Regra("PUT", "/abrigos/{abrigo_id}/estoque/{item_id}/status", GEREM_LUGAR),
    "pedir_item": Regra("PUT", "/abrigos/{abrigo_id}/estoque/{item_id}/pedido", GEREM_LUGAR),
    "cancelar_pedido_item": Regra("DELETE", "/abrigos/{abrigo_id}/estoque/{item_id}/pedido", GEREM_LUGAR),
    "usar_item": Regra("PUT", "/abrigos/{abrigo_id}/estoque/{item_id}/uso", GEREM_LUGAR),
    "mudar_taxas": Regra("PUT", "/abrigos/{abrigo_id}/taxas", ("gestor_abrigo",)),  # o centro não consome
    # abrigados (ADR 0006): só o gestor de abrigo; a API confere o dono
    "registrar_chegada": Regra("POST", "/abrigos/{abrigo_id}/chegadas", ("gestor_abrigo",)),
    "pessoas_abrigo": Regra("GET", "/abrigos/{abrigo_id}/pessoas", ("gestor_abrigo",)),
    "registrar_saida": Regra("POST", "/abrigados/{pessoa_id}/saida", ("gestor_abrigo",)),
    "lotacao_abrigo": Regra("GET", "/abrigos/{abrigo_id}/lotacao", ("gestor_abrigo",)),
    "buscar_abrigados": Regra("POST", "/abrigos/{abrigo_id}/busca", ("gestor_abrigo",)),
    # Gestor Regional (ADR 0010): nasce pendente; a confirmação fica com QUEM_CONFIRMA_REGIONAL
    "meu_status_regional": Regra("GET", "/regional/eu", ("gestor_regional",)),
    "regionais_pendentes": Regra("GET", "/admin/regionais", QUEM_CONFIRMA_REGIONAL),
    "confirmar_regional": Regra("POST", "/admin/regionais/{uid}/confirmar", QUEM_CONFIRMA_REGIONAL),
    "cadastrar_gestor": Regra("POST", "/admin/gestores-abrigo", QUEM_CONFIRMA_REGIONAL),
    "cadastrar_regional": Regra("POST", "/admin/regionais", QUEM_CONFIRMA_REGIONAL),
    # cobertura do Regional confirmado (ADR 0011); a API recusa o pendente e responde 404 fora da cobertura
    "mapa_regional": Regra("GET", "/regional/mapa", ("gestor_regional",)),
    "buscar_municipios": Regra("GET", "/municipios", ("gestor_regional",)),
    "salvar_municipios": Regra("PUT", "/regional/municipios", ("gestor_regional",)),
    "assumir_abrigo": Regra("POST", "/regional/abrigos/{abrigo_id}/assumir", ("gestor_regional",)),
    "verificar_abrigo": Regra("POST", "/regional/abrigos/{abrigo_id}/verificar", ("gestor_regional",)),
    "painel_regional": Regra("GET", "/regional/painel", ("gestor_regional",)),
    "abrigo_regional": Regra("GET", "/regional/abrigos/{abrigo_id}", ("gestor_regional",)),
    # pedidos (ADR 0012): o Regional manda ou escala; o gestor do destino recebe. Os a caminho chegam ao gestor
    # embutidos na página do estoque, então a lista do abrigo não tem ação aqui.
    "pedido_enviar": Regra("POST", "/regional/pedidos/{pedido_id}/enviar", ("gestor_regional",)),
    "pedido_escalar": Regra("POST", "/regional/pedidos/{pedido_id}/escalar", ("gestor_regional",)),
    "pedido_cancelar": Regra("POST", "/regional/pedidos/{pedido_id}/cancelar", ("gestor_regional",)),
    # necessidades (ADR 0021): a lista com as origens sugeridas, e contar e pedir onde o gestor não conta
    "necessidades_regional": Regra("GET", "/regional/necessidades", ("gestor_regional",)),
    "envios_regional": Regra("GET", "/regional/envios", ("gestor_regional",)),
    "contestacoes_regional": Regra("GET", "/regional/contestacoes", ("gestor_regional",)),  # ADR 0026
    "contestacao_decidir": Regra("POST", "/regional/pedidos/{pedido_id}/contestacao", ("gestor_regional",)),
    "regional_contar": Regra("PUT", "/regional/abrigos/{abrigo_id}/estoque/{item_id}/contagem", ("gestor_regional",)),
    "regional_pedir": Regra("PUT", "/regional/abrigos/{abrigo_id}/estoque/{item_id}/pedido", ("gestor_regional",)),
    # itens que os gestores criaram (ADR 0022)
    "itens_novos": Regra("GET", "/regional/itens-novos", ("gestor_regional",)),
    "item_aprovar": Regra("POST", "/regional/itens-novos/{item_id}/aprovar", ("gestor_regional",)),
    "item_juntar": Regra("POST", "/regional/itens-novos/{item_id}/juntar", ("gestor_regional",)),
    # busca de pessoas por nome (ADR 0017): o nome vai no corpo do POST, nunca na URL
    "buscar_pessoas_regional": Regra("POST", "/regional/busca", ("gestor_regional",)),
    # a origem confirma a saída (ADR 0020); os avisos são a faixa no topo da tela dela
    "avisos_abrigo": Regra("GET", "/abrigos/{abrigo_id}/avisos", ("gestor_abrigo",)),
    "saida_confirmar": Regra("POST", "/abrigos/{abrigo_id}/saidas/{pedido_id}/saiu", ("gestor_abrigo",)),
    "saida_recusar": Regra("POST", "/abrigos/{abrigo_id}/saidas/{pedido_id}/recusar", ("gestor_abrigo",)),
    "pedido_receber": Regra("POST", "/abrigos/{abrigo_id}/pedidos/{pedido_id}/receber", GEREM_LUGAR),
    # centros de distribuição (ADR 0013): o Regional recebe os dele no painel; a lista inteira é do admin
    "centros": Regra("GET", "/centros", ("admin",)),
    "criar_centro": Regra("POST", "/centros", GEREM_CENTROS),
    "municipio_centro": Regra("GET", "/centros/municipio", GEREM_CENTROS),
    "editar_centro": Regra("PUT", "/centros/{centro_id}", GEREM_CENTROS),
    # abrigo sensível só com aprovação do par Regional + abrigo (ADR 0011), por QUEM_CONFIRMA_REGIONAL
    "sensiveis_pendentes": Regra("GET", "/admin/sensiveis", QUEM_CONFIRMA_REGIONAL),
    "aprovar_sensivel": Regra("POST", "/admin/sensiveis/{regional_id}/{abrigo_id}/aprovar", QUEM_CONFIRMA_REGIONAL),
    "revogar_sensivel": Regra("POST", "/admin/sensiveis/{regional_id}/{abrigo_id}/revogar", QUEM_CONFIRMA_REGIONAL),
    "conferir_sensivel": Regra("POST", "/admin/sensiveis/{regional_id}/{abrigo_id}/conferir", QUEM_CONFIRMA_REGIONAL),
    # a ONG e os abrigos dela (ADR 0018): a ONG é o papel `org`; a API confere o escopo e responde 404 fora dele
    "ong_abrigos": Regra("GET", "/ong/abrigos", ("org",)),
    "ong_municipio": Regra("GET", "/ong/abrigos/municipio", ("org",)),
    "ong_criar_abrigo": Regra("POST", "/ong/abrigos", ("org",)),
    "ong_convidar": Regra("POST", "/ong/convites", ("org",), 60),
    "ong_convites": Regra("GET", "/ong/convites", ("org",)),
    "ong_cancelar_convite": Regra("POST", "/ong/convites/{convite_id}/cancelar", ("org",)),
    "ong_remover_gestor": Regra("POST", "/ong/abrigos/{abrigo_id}/gestor/remover", ("org",)),
    "ong_itens": Regra("GET", "/ong/itens", ("org",)),
    "ong_pedir": Regra("POST", "/ong/pedidos", ("org",), 60),
    "ong_pedidos": Regra("GET", "/ong/pedidos", ("org",)),
    # o gestor de abrigo e o convite da ONG (ADR 0018); o código vai no corpo, nunca no caminho
    "convite_consultar": Regra("POST", "/convites-gestao/consultar", ("gestor_abrigo",)),
    "convite_aceitar": Regra("POST", "/convites-gestao/aceitar", ("gestor_abrigo",)),
    "convite_recusar": Regra("POST", "/convites-gestao/recusar", ("gestor_abrigo",)),
    "gestor_sair": Regra("POST", "/abrigos/{abrigo_id}/gestor/sair", ("gestor_abrigo",)),
    "gestor_sair_ong": Regra("POST", "/abrigos/{abrigo_id}/ong/sair", ("gestor_abrigo",)),
}

_PARAM = re.compile(r"\{(\w+)\}")


class Recusa(Exception):
    def __init__(self, status: int, detalhe: str):
        super().__init__(detalhe)
        self.status, self.detalhe = status, detalhe


def montar_caminho(modelo: str, params: dict, eu: int) -> str:
    def troca(m):
        nome = m.group(1)
        if nome == "eu":
            return str(eu)
        valor = params.get(nome)
        if valor is None or str(valor) in ("", ".", ".."):
            raise Recusa(400, f"Parâmetro {nome} inválido")
        return quote(str(valor), safe="")  # nunca deixa escapar do caminho ("/", "..")
    return _PARAM.sub(troca, modelo)


def encaminhar(api, nome: str, papel: str | None, eu: int | None, pedido: dict) -> tuple[int, object]:
    """Aplica a política e chama a API. Devolve (status, json)."""
    if not isinstance(pedido, dict) or any(not isinstance(pedido.get(k) or {}, dict) for k in ("p", "q")):
        raise Recusa(400, "Pedido inválido")
    regra = POLITICA.get(nome)
    if regra is None or eu is None or papel not in regra.papeis:
        raise Recusa(403, "Seu perfil não pode fazer isto")
    caminho = montar_caminho(regra.caminho, pedido.get("p") or {}, eu)
    kw = {}
    if pedido.get("q"):
        kw["params"] = pedido["q"]
    if regra.metodo in ("POST", "PUT") and pedido.get("corpo") is not None:
        kw["json"] = pedido["corpo"]
    return api(regra.metodo, caminho, usuario=eu, timeout=regra.timeout, **kw)
