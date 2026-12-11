"""Issue #221: "Checar lugar" só com fonte verificável, com rótulo da origem.

Contrato público do cartão (`Sugestao.publico`):
- TikTok real (tipo `tiktok` + host TikTok): `tiktok_url` e `fonte_url` com a URL;
- Oficial/OSM (`gdf`, `ibram`, `secec`, `setur`, `osm`): só `fonte_url`, nunca `tiktok_url`;
- Sem fonte ou URL placeholder/não-http(s): as duas `None` e o cartão segue normal.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest

from src.orquestracao.llm import ClienteLLM
from src.salas.gerenciador_salas import GerenciadorSalas
from src.salas.modelos import Sugestao, url_fonte_verificavel
from src.salas.repositorio import RepositorioMemoria

AGORA = datetime(2026, 11, 17, 10, 0)


def _sugestao(**kw) -> Sugestao:
    dados = dict(
        id="A", posicao=1, lugar_id="l1", nome="Lugar Teste", tipo="Parque",
        ra="Plano Piloto", regiao_texto="Plano Piloto", endereco="Eixo Monumental",
        inicio=datetime(2026, 11, 21, 18, 0), fim=datetime(2026, 11, 21, 22, 0),
        horario_texto="sábado 18h–22h", horario_situacao="aberto",
        contagem="2 de 2 podem", consumo_rs=Decimal("0.00"),
        gasto_min=Decimal("0.00"), gasto_max=Decimal("10.00"),
        tempo_medio_min=20, tempo_max_min=30, nota_justica=1.0, pontuacao=1.0,
        explicacao="Combina com o grupo.", tiktok_url=None, fonte="fonte",
        fonte_tipo="tiktok", vibes=[],
    )
    dados.update(kw)
    return Sugestao(**dados)


@pytest.mark.parametrize("fonte_tipo,url", [
    ("gdf", "https://www.esporte.df.gov.br/centros-olimpicos-e-paralimpicos/"),
    ("ibram", "https://www.ibram.df.gov.br/parques-do-df/"),
    ("secec", "https://www.cultura.df.gov.br/biblioteca-nacional-de-brasilia/"),
    ("setur", "https://www.turismo.df.gov.br/"),
    ("osm", "https://www.openstreetmap.org/way/123456"),
])
def test_fonte_oficial_nunca_vira_tiktok_url(fonte_tipo, url):
    cartao = _sugestao(fonte_tipo=fonte_tipo, tiktok_url=url).publico()
    assert cartao["fonte_url"] == url
    assert cartao["tiktok_url"] is None
    assert cartao["fonte_tipo"] == fonte_tipo
    assert cartao["nome"] == "Lugar Teste"


@pytest.mark.parametrize("url", [
    "https://www.tiktok.com/@curador/video/7639004652855414017",
    "https://vt.tiktok.com/ZSabc123/",
])
def test_tiktok_real_preserva_tiktok_url_e_fonte_url(url):
    s = _sugestao(fonte_tipo="tiktok", tiktok_url=url)
    cartao = s.publico()
    assert s.eh_fonte_tiktok()
    assert cartao["tiktok_url"] == url
    assert cartao["fonte_url"] == url


def test_tipo_tiktok_com_host_nao_tiktok_nao_e_video():
    url = "https://www.turismo.df.gov.br/"
    s = _sugestao(fonte_tipo="tiktok", tiktok_url=url)
    cartao = s.publico()
    assert not s.eh_fonte_tiktok()
    assert cartao["tiktok_url"] is None
    assert cartao["fonte_url"] == url


@pytest.mark.parametrize("url", [
    None, "", "   ", "#", "sem fonte", "/lugares/123",
    "javascript:alert(1)", "ftp://exemplo.test/lugar",
    "https://exemplo.test/lugar com espaco",
])
def test_sem_fonte_verificavel_cartao_segue_sem_url_publica(url):
    cartao = _sugestao(fonte_tipo="secec", tiktok_url=url).publico()
    assert cartao["fonte_url"] is None
    assert cartao["tiktok_url"] is None
    # O lugar continua aparecendo normalmente no cartão (só sem o botão).
    assert cartao["nome"] == "Lugar Teste"
    assert url_fonte_verificavel(url) is None


def _gerar_painel(lugar: dict):
    g = GerenciadorSalas(
        RepositorioMemoria(),
        relogio=lambda: AGORA,
        lugares=[lugar],
        cliente_llm=ClienteLLM(offline=True),
    )
    sala, tok_org = g.criar_sala("Parque no Sábado", "Bia", True)
    p1, t1 = g.entrar(sala.codigo, "Bia", True, "Águas Claras", "sábado à tarde", "50", "parque, metrô")
    p2, t2 = g.entrar(sala.codigo, "Leo", True, "Taguatinga", "sábado à tarde", "50", "parque, ônibus")
    g.confirmar(sala.codigo, p1.id, t1)
    g.confirmar(sala.codigo, p2.id, t2)
    return g.gerar_sugestoes(sala.codigo, tok_org)


def _lugar_base(**kw) -> dict:
    lugar = {
        "id": "lugar_teste_221",
        "nome": "Parque Teste 221",
        "tipo_de_role": "Ao Ar Livre / Parque",
        "regiao_administrativa": "Águas Claras",
        "endereco": "Av. Castanheiras, Águas Claras",
        "lat": -15.8342,
        "lng": -48.0268,
        "custo_medio_rs": 0.0,
        "horario_funcionamento": "Todos os dias: 6h às 22h",
        "vibes": ["Ao Ar Livre"],
        "resumo_sensorial": "Parque arborizado com trilhas.",
    }
    lugar.update(kw)
    return lugar


def test_painel_oficial_expoe_fonte_url_sem_tiktok_url():
    painel = _gerar_painel(_lugar_base(
        fonte_tipo="secec",
        fonte_url="https://www.cultura.df.gov.br/biblioteca-nacional-de-brasilia/",
        verificado_em="2026-12-03",
    ))
    assert len(painel["sugestoes"]) == 1
    cartao = painel["sugestoes"][0]
    assert cartao["fonte_tipo"] == "secec"
    assert cartao["fonte_url"] == "https://www.cultura.df.gov.br/biblioteca-nacional-de-brasilia/"
    assert cartao["tiktok_url"] is None


def test_painel_sem_fonte_mantem_cartao_sem_url_verificavel():
    painel = _gerar_painel(_lugar_base(fonte_tipo="secec", fonte_url=""))
    assert len(painel["sugestoes"]) == 1
    cartao = painel["sugestoes"][0]
    assert cartao["nome"] == "Parque Teste 221"
    assert cartao["fonte_url"] is None
    assert cartao["tiktok_url"] is None
