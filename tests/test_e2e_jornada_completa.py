"""Suíte E2E da jornada completa, auditoria zero vazamento (RNF-02) e validação do SLA (RNF-14) — Issue #135.

Cobre em execução 100% offline/determinística (compatível com CI/CD):
1. Jornada completa via API HTTP + persistência real em SQLite (`RepositorioSupabase` + `RepositorioAuthSQL`):
   Cadastro/Login -> Criar sala e vincular -> 3 participantes (2 texto + 1 voz mockada com consentimento) ->
   Gerar sugestões (Multiagente LangGraph + RAG curado + Base aberta oficial) -> Votar -> Fechar resultado ->
   Pós-Rolê (despesa, rateio Decimal/Fraction, Pix BR Code CRC16, baixa individual) -> Persistência pós-reinício;
2. Fechamento automático no último voto e bloqueio de voto após encerramento;
3. Auditoria automática zero vazamento (`RNF-02`) em painel público, cartões, payloads ao LLM espião,
   `MultiAgentState`/`Cofre`, logs (`caplog`), fallback determinístico e `varrer_cartao`;
4. Validação unitária e execução offline do script de medição de SLA (`scripts/medir_sla_multiagente.py`).
"""
from __future__ import annotations

import json
import logging
import re
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scripts import medir_sla_multiagente as sla_mod
from src.agentes import pessoal, validacao
from src.orquestracao import grafo as grafo_mod
from src.orquestracao.contratos import Cofre, Membro
from src.orquestracao.estado import dados_privados_no_estado, serializar_estado
from src.orquestracao.llm import ClienteLLM
from src.auth import rotas as auth_rotas
from src.auth.rotas import GerenciadorAuth
from src.db.repositorio_auth import RepositorioAuthSQL
from src.db.supabase_client import RepositorioSupabase, SupabaseClient
from src.financas.pix import crc_confere, ler_campos
from src.interpretador.campos import interpretar_campos
from src.main import app
from src.rag import busca_vetorial
from src.salas import rotas as salas_rotas
from src.salas.gerenciador_salas import GerenciadorSalas
from src.salas.sugestoes import _explicacao
from src.salas.janelas import JanelaComum
from src.salas.repositorio import RepositorioMemoria, trocar_repositorio
from src.voz import rotas as voz_rotas
from src.voz.limites import Cotas
from src.voz.transcrever import Transcricao

AGORA_E2E = datetime(2026, 12, 10, 10, 0)
AUDIO_WEBM_FAKE = b"\x1a\x45\xdf\xa3" + b"audio-secreto-e2e-voz" * 6
TRANSCRICAO_VOZ_MOCK = "Sábado das 14h às 18h"
FONTES_BASE_ABERTA = frozenset({"gdf", "ibram", "secec", "setur", "osm"})


class _TranscritorE2EFalso:
    """Mock determinístico de transcrição de voz sem chamadas externas."""

    def __init__(self, texto: str = TRANSCRICAO_VOZ_MOCK):
        self.texto = texto
        self.chamadas: list[bytes] = []

    def __call__(self, audio: bytes) -> Transcricao:
        self.chamadas.append(audio)
        return Transcricao(
            texto=self.texto,
            modelo="openai/whisper-large-v3-turbo",
            latencia_s=1.2,
            duracao_s=10,
            custo_usd=0.00005,
        )


@contextmanager
def _montar_servidor_persistente(
    db_path: Path,
    *,
    cliente_llm: ClienteLLM | None = None,
    lugares: list[dict] | None = None,
    usar_multiagente: bool = True,
    transcritor: _TranscritorE2EFalso | None = None,
):
    """Instancia FastAPI TestClient ligado a SQLite real em disco (salas + auth)."""
    cli_db = SupabaseClient(database_url=None, db_path=db_path)
    cli_db.garantir_schema()
    repo_salas = RepositorioSupabase(cli_db)
    repo_auth = RepositorioAuthSQL(cli_db)
    trocar_repositorio(repo_salas)

    gerenciador = GerenciadorSalas(
        repo=repo_salas,
        relogio=lambda: AGORA_E2E,
        lugares=lugares,
        cliente_llm=cliente_llm or ClienteLLM(offline=True),
        usar_multiagente=usar_multiagente,
        incluir_base_aberta=True if lugares is None else False,
    )
    auth = GerenciadorAuth(repo_auth)
    cotas = Cotas()
    tr_falso = transcritor or _TranscritorE2EFalso()

    app.dependency_overrides[salas_rotas.obter_gerenciador] = lambda: gerenciador
    app.dependency_overrides[auth_rotas.obter_auth] = lambda: auth
    app.dependency_overrides[voz_rotas.obter_transcritor] = lambda: tr_falso
    app.dependency_overrides[voz_rotas.obter_cotas] = lambda: cotas
    try:
        with TestClient(app) as client:
            yield client, gerenciador, auth, cli_db, tr_falso
    finally:
        app.dependency_overrides.clear()
        trocar_repositorio(None)
        cli_db.fechar()


def _entrar_e_confirmar(
    client: TestClient,
    codigo: str,
    *,
    nome: str,
    origem: str,
    horarios: str,
    teto: str,
    preferencias: str,
) -> dict[str, str]:
    r_entrar = client.post(
        f"/api/salas/{codigo}/participantes",
        json={
            "nome": nome,
            "maior_de_idade": True,
            "origem": origem,
            "horarios": horarios,
            "teto": teto,
            "preferencias": preferencias,
        },
    )
    assert r_entrar.status_code == 201, r_entrar.text
    corpo = r_entrar.json()
    assert corpo["confirmado"] is False

    r_conf = client.post(
        f"/api/salas/{codigo}/participantes/{corpo['participante_id']}/confirmar",
        headers={"X-Token": corpo["token"]},
    )
    assert r_conf.status_code == 200, r_conf.text
    assert r_conf.json()["confirmado"] is True
    return {"id": corpo["participante_id"], "token": corpo["token"]}


# ------------------------------------------------------------------ 1. Jornada E2E completa + persistência

def test_e2e_jornada_completa_com_voz_multiagente_base_aberta_pos_role_e_persistencia(
    monkeypatch,
    tmp_path: Path,
    caplog,
):
    """Jornada completa fim a fim via API real sobrevivendo a reinício do servidor."""
    monkeypatch.setenv("OFFLINE", "1")
    busca_vetorial.limpar_cache()
    db_path = tmp_path / "e2e_jornada.db"
    email_org = "rafaela.e2e@exemplo.com"
    senha_org = "SenhaForteE2E#2026"
    chave_pix_org = "rafaela.pix@exemplo.com"

    with _montar_servidor_persistente(db_path) as (client, _g, _auth, _cli, tr_falso):
        # 1. Cadastro e Login (/api/auth)
        r_cad = client.post(
            "/api/auth/cadastro",
            json={
                "nome": "Rafaela",
                "email": email_org,
                "senha": senha_org,
                "maior_de_idade": True,
                "bairro_padrao": "Asa Sul (SQS 308)",
                "transporte_padrao": "Metrô / Ônibus",
            },
        )
        assert r_cad.status_code == 201, r_cad.text
        cad_json = r_cad.json()
        assert "senha_hash" not in cad_json["usuario"]

        assert client.post(
            "/api/auth/login",
            json={"email": email_org, "senha": "senha-errada"},
        ).status_code == 401

        r_login = client.post(
            "/api/auth/login",
            json={"email": email_org, "senha": senha_org},
        )
        assert r_login.status_code == 200, r_login.text
        auth_token = r_login.json()["token"]

        r_me = client.get("/api/auth/me", headers={"X-Auth-Token": auth_token})
        assert r_me.status_code == 200
        assert r_me.json()["usuario"]["email"] == email_org

        # 2. Criar sala e vincular como organizadora
        r_sala = client.post(
            "/api/salas",
            json={"nome_role": "Sábado da Residência", "organizador": "Rafaela", "maior_de_idade": True},
        )
        assert r_sala.status_code == 201, r_sala.text
        sala_dados = r_sala.json()
        codigo = sala_dados["codigo"]
        tok_org = sala_dados["token_organizador"]

        # Segurança (#131): vincular como organizador exige X-Token da sala
        assert client.post(
            "/api/auth/salas",
            headers={"X-Auth-Token": auth_token},
            json={"codigo": codigo, "papel": "organizador"},
        ).status_code == 403

        r_vinc = client.post(
            "/api/auth/salas",
            headers={"X-Auth-Token": auth_token, "X-Token": tok_org},
            json={"codigo": codigo, "papel": "organizador"},
        )
        assert r_vinc.status_code == 200, r_vinc.text
        assert any(s["codigo"] == codigo and s["papel"] == "organizador" for s in r_vinc.json()["salas_vinculadas"])

        # 3. Entrar 3 participantes (2 texto + 1 voz mockada com consentimento)
        rafa = _entrar_e_confirmar(
            client, codigo,
            nome="Rafaela",
            origem="Asa Sul SQS 308",
            horarios="sábado das 13h às 18h",
            teto="113",
            preferencias="parque ou restaurante ou café, vou de metrô",
        )
        bruno = _entrar_e_confirmar(
            client, codigo,
            nome="Bruno",
            origem="Águas Claras perto da estação",
            horarios="sábado das 13h às 18h",
            teto="79",
            preferencias="parque ao ar livre ou café calmo, vou de metrô",
        )

        # Sem consentimento de voz -> 403
        assert client.post(
            f"/api/salas/{codigo}/voz/horarios",
            content=AUDIO_WEBM_FAKE,
        ).status_code == 403

        # Com consentimento de voz -> 200 sem retenção nem log de fala/áudio
        with caplog.at_level(logging.DEBUG):
            r_voz = client.post(
                f"/api/salas/{codigo}/voz/horarios",
                headers={"X-Consentimento-Voz": "1"},
                content=AUDIO_WEBM_FAKE,
            )
        assert r_voz.status_code == 200, r_voz.text
        assert r_voz.headers.get("Cache-Control") == "no-store"
        horarios_clara = r_voz.json()["texto"]
        assert horarios_clara == TRANSCRICAO_VOZ_MOCK
        assert len(tr_falso.chamadas) == 1
        assert TRANSCRICAO_VOZ_MOCK not in caplog.text
        assert "audio-secreto-e2e-voz" not in caplog.text

        clara = _entrar_e_confirmar(
            client, codigo,
            nome="Clara",
            origem="Guará",
            horarios=horarios_clara,
            teto="87",
            preferencias="café ou parque ecológico ou galeria, vou de Uber",
        )

        painel_pre = client.get(f"/api/salas/{codigo}").json()
        assert painel_pre["preencheram"] == "3 de 3"
        assert painel_pre["pode_gerar_sugestoes"] is True

        # 4. Gerar sugestões (Multiagente + RAG curado + Base aberta oficial)
        r_sug = client.post(f"/api/salas/{codigo}/gerar-sugestoes", headers={"X-Token": tok_org})
        assert r_sug.status_code == 200, r_sug.text
        painel_sug = r_sug.json()
        assert painel_sug["status"] == "votacao"
        assert painel_sug["motor"] == "multiagente_langgraph"
        sugestoes = painel_sug["sugestoes"]
        assert 3 <= len(sugestoes) <= 4
        fontes = {s.get("fonte_tipo") for s in sugestoes}
        assert "tiktok" in fontes, f"Esperava base curada (tiktok) em {fontes}"
        # Qual base ganha o ranking depende do grupo: este só via a base aberta quando a 1ª busca falhava (#189).
        # A integração é provada na Pesquisa e no gerenciador (test_integracao_base_aberta.py); aqui, fonte conhecida.
        assert fontes <= {"tiktok"} | FONTES_BASE_ABERTA, f"Fonte desconhecida em {fontes}"

        # Visão privada por participante (RF-15 / RNF-02)
        for p in (rafa, bruno, clara):
            visao = client.get(f"/api/salas/{codigo}/participantes/{p['id']}", headers={"X-Token": p["token"]})
            assert visao.status_code == 200
            assert set(visao.json()["meu_custo_e_tempo"]) == {s["id"] for s in sugestoes}
        assert client.get(
            f"/api/salas/{codigo}/participantes/{rafa['id']}",
            headers={"X-Token": bruno["token"]},
        ).status_code == 403

        # 5. Votar (2 de 3) e fechar votação pelo organizador
        escolhida = sugestoes[0]["id"]
        segunda = sugestoes[1]["id"]
        assert client.post(
            f"/api/salas/{codigo}/votar",
            headers={"X-Token": rafa["token"]},
            json={"participante_id": rafa["id"], "opcoes": [escolhida, segunda]},
        ).status_code == 200
        r_v2 = client.post(
            f"/api/salas/{codigo}/votar",
            headers={"X-Token": bruno["token"]},
            json={"participante_id": bruno["id"], "opcoes": [escolhida]},
        )
        assert r_v2.status_code == 200
        assert r_v2.json()["status"] == "votacao"
        assert r_v2.json()["placar"][escolhida] == 2

        r_fechar = client.post(f"/api/salas/{codigo}/fechar-votacao", headers={"X-Token": tok_org})
        assert r_fechar.status_code == 200, r_fechar.text
        painel_fim = r_fechar.json()
        assert painel_fim["status"] == "orquestrado"
        assert painel_fim["resultado"]["sugestao_id"] == escolhida
        assert "orquestrado" in painel_fim["resultado"]["mensagem"].lower()
        assert painel_fim["resultado"]["resumo_whatsapp"]
        assert painel_fim["resultado"]["link_agenda"]

        # 6. Pós-Rolê (Tela 4): despesa, rateio, Pix BR Code e baixa individual
        r_desp = client.post(
            f"/api/salas/{codigo}/despesas",
            headers={"X-Token": rafa["token"]},
            json={
                "valor_total_rs": "150.00",
                "chave_pix": chave_pix_org,
                "descricao": "Café e petiscos",
                "participantes_presentes": [rafa["id"], bruno["id"], clara["id"]],
                "itens": [{"descricao": "Bolo especial", "valor": "30.00", "excluidos": [clara["id"]]}],
            },
        )
        assert r_desp.status_code == 201, r_desp.text
        desp = r_desp.json()
        desp_id = desp["id"]
        # Comum: 120 / 3 = 40.00 cada; Bolo 30 / 2 = 15.00 para Rafa e Bruno -> Bruno 55.00, Clara 40.00
        rateios_por_id = {r["devedor_participante_id"]: r["valor_rs"] for r in desp["rateios"]}
        assert rateios_por_id == {bruno["id"]: "55.00", clara["id"]: "40.00"}

        # Devedor vê apenas o próprio rateio e código Pix CRC16 válido
        r_desp_bruno = client.get(f"/api/salas/{codigo}/despesas/{desp_id}", headers={"X-Token": bruno["token"]})
        assert r_desp_bruno.status_code == 200
        assert "rateios" not in r_desp_bruno.json()
        assert r_desp_bruno.json()["meu_rateio"]["valor_rs"] == "55.00"

        r_pix_clara = client.get(f"/api/salas/{codigo}/despesas/{desp_id}/pix", headers={"X-Token": clara["token"]})
        assert r_pix_clara.status_code == 200
        pix_clara = r_pix_clara.json()
        assert pix_clara["valor_rs"] == "40.00"
        assert crc_confere(pix_clara["codigo_pix"])
        assert ler_campos(pix_clara["codigo_pix"])["54"] == "40.00"
        assert pix_clara["aviso_conferencia"]

        # Somente pagadora ou organizador pode dar baixa; devedor recebe 403
        assert client.post(
            f"/api/salas/{codigo}/despesas/{desp_id}/rateios/{bruno['id']}/pagar",
            headers={"X-Token": bruno["token"]},
        ).status_code == 403

        r_b1 = client.post(
            f"/api/salas/{codigo}/despesas/{desp_id}/rateios/{bruno['id']}/pagar",
            headers={"X-Token": rafa["token"]},
        )
        assert r_b1.status_code == 200 and r_b1.json()["despesa_quitada"] is False
        r_b2 = client.post(
            f"/api/salas/{codigo}/despesas/{desp_id}/rateios/{clara['id']}/pagar",
            headers={"X-Token": tok_org},
        )
        assert r_b2.status_code == 200 and r_b2.json()["despesa_quitada"] is True

    # 7. Simular reinício do servidor com nova instância apontando para o mesmo SQLite
    with _montar_servidor_persistente(db_path) as (client2, _g2, _auth2, _cli2, _tr2):
        r_me2 = client2.get("/api/auth/me", headers={"X-Auth-Token": auth_token})
        assert r_me2.status_code == 200
        assert any(s["codigo"] == codigo for s in r_me2.json()["salas_vinculadas"])

        painel_pos = client2.get(f"/api/salas/{codigo}").json()
        assert painel_pos["status"] == "orquestrado"
        assert painel_pos["motor"] == "multiagente_langgraph"
        assert painel_pos["resultado"]["sugestao_id"] == escolhida
        assert len(painel_pos["sugestoes"]) == len(sugestoes)

        visao_bruno = client2.get(
            f"/api/salas/{codigo}/participantes/{bruno['id']}",
            headers={"X-Token": bruno["token"]},
        ).json()
        assert visao_bruno["meus_votos"] == [escolhida]
        assert set(visao_bruno["meu_custo_e_tempo"]) == {s["id"] for s in sugestoes}

        r_desp_pos = client2.get(f"/api/salas/{codigo}/despesas", headers={"X-Token": rafa["token"]})
        assert r_desp_pos.status_code == 200
        desp_pos = r_desp_pos.json()["despesas"][0]
        assert desp_pos["quitado"] is True
        assert desp_pos["valor_total_rs"] == "150.00"
        assert all(r["pago"] is True for r in desp_pos["rateios"])


def test_e2e_ultimo_voto_fecha_automaticamente_e_bloqueia_voto_apos_orquestrado(monkeypatch, tmp_path: Path):
    """Quando todos os 3 confirmados votam, a votação fecha automaticamente e persiste no SQLite."""
    monkeypatch.setenv("OFFLINE", "1")
    busca_vetorial.limpar_cache()
    db_path = tmp_path / "e2e_auto_close.db"

    with _montar_servidor_persistente(db_path) as (client, _g, _auth, _cli, _tr):
        r_sala = client.post(
            "/api/salas",
            json={"nome_role": "Votação Completa", "organizador": "Rafaela", "maior_de_idade": True},
        )
        codigo, tok_org = r_sala.json()["codigo"], r_sala.json()["token_organizador"]
        membros = [
            _entrar_e_confirmar(
                client, codigo,
                nome="Rafaela", origem="Asa Sul SQS 308", horarios="sábado das 13h às 18h",
                teto="113", preferencias="parque ou restaurante ou café, vou de metrô",
            ),
            _entrar_e_confirmar(
                client, codigo,
                nome="Bruno", origem="Águas Claras perto da estação", horarios="sábado das 13h às 18h",
                teto="79", preferencias="parque ao ar livre ou café calmo, vou de metrô",
            ),
            _entrar_e_confirmar(
                client, codigo,
                nome="Clara", origem="Guará", horarios="sábado das 14h às 18h",
                teto="87", preferencias="café ou parque ecológico ou galeria, vou de Uber",
            ),
        ]
        sug = client.post(f"/api/salas/{codigo}/gerar-sugestoes", headers={"X-Token": tok_org}).json()["sugestoes"]
        alvo = sug[0]["id"]

        for idx, m in enumerate(membros):
            rv = client.post(
                f"/api/salas/{codigo}/votar",
                headers={"X-Token": m["token"]},
                json={"participante_id": m["id"], "opcoes": [alvo]},
            )
            assert rv.status_code == 200
            esperado = "orquestrado" if idx == len(membros) - 1 else "votacao"
            assert rv.json()["status"] == esperado

        # Novo voto após encerramento deve retornar 409
        assert client.post(
            f"/api/salas/{codigo}/votar",
            headers={"X-Token": membros[0]["token"]},
            json={"participante_id": membros[0]["id"], "opcoes": [alvo]},
        ).status_code == 409


# ------------------------------------------------------------------ 2. Auditoria RNF-02 zero vazamento

class _RespLLMEspia:
    status_code = 200

    def __init__(self, payload: dict, modelo: str):
        self._payload = {
            "model": modelo,
            "choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}],
            "usage": {"total_tokens": 110, "cost": 0.0001},
        }

    def json(self):
        return self._payload


class _SessaoLLMEspia:
    """Captura integralmente todos os payloads enviados ao LLM para auditoria RNF-02."""

    def __init__(self):
        self.payloads: list[dict] = []

    def post(self, url, json=None, timeout=None, headers=None):  # noqa: A002
        self.payloads.append(json)
        agente = json["response_format"]["json_schema"]["name"]
        conteudo = json["messages"][1]["content"]
        if agente == "pesquisa_planejar":
            resp = {
                "consultas": [
                    {"texto": "parque restaurante cafe tranquilo", "tipos_role": [], "exigir": [], "ras": []}
                ],
                "raciocinio": "buscar opções compatíveis com as preferências agregadas",
            }
        elif agente == "pesquisa_selecionar":
            m = re.search(
                r'<dados origem="documentos_da_base" marca="(\w+)">\n(.*)\n</dados marca="\1">',
                conteudo,
                re.DOTALL,
            )
            docs = __import__("json").loads(m.group(2))
            resp = {
                "candidatos": [
                    {"id": d["id"], "motivo": "Boa opção para o grupo.", "trecho": d["nome"]}
                    for d in docs[:10]
                ],
                "observacao": "",
            }
        elif agente == "comunicacao":
            m = re.search(
                r'<dados origem="fatos_dos_cartoes" marca="(\w+)">\n(.*)\n</dados marca="\1">',
                conteudo,
                re.DOTALL,
            )
            fatos = __import__("json").loads(m.group(2))["cartoes"]
            resp = {
                "cartoes": [
                    {
                        "id": f["id"],
                        "titulo": f"Rolê em {f['ra_do_lugar'] or 'Brasília'}",
                        "resumo_acesso": "Fica em boa localização para o grupo chegar junto.",
                        "por_que_combina": "Combina com o estilo pedido e cabe no orçamento do grupo.",
                    }
                    for f in fatos
                ]
            }
        else:
            resp = {"afirmacoes": [], "exposicoes": []}
        return _RespLLMEspia(resp, json["model"])


def _lugares_auditoria_rnf02() -> list[dict]:
    """Lugares controlados para exercitar Comunicação LLM, Juiz e explicação com e sem restrição faltante."""
    return [
        {
            "id": "aud_1",
            "nome": "Bistrô Jardim Verde",
            "tipo_de_role": "Restaurante / Gastronomia",
            "regiao_administrativa": "Taguatinga",
            "endereco": "QNA 10 Lote 2",
            "lat": -15.830,
            "lng": -48.055,
            "custo_medio_rs": 35.0,
            "horario_funcionamento": "Todos os dias: 11h às 23h",
            "vibes": ["Calmo / Bom para Conversar"],
            "resumo_sensorial": (
                "Cardápio vegetariano, vegano, sem glúten e zero lactose, com entrada acessível sem degraus."
            ),
            "fonte_tipo": "tiktok",
            "tiktok_url": "https://www.tiktok.com/@teste/video/1",
            "autor_tiktok": "@teste",
            "data_publicacao": "01/11/2026",
        },
        {
            "id": "aud_2",
            "nome": "Café Parque das Árvores",
            "tipo_de_role": "Cafeteria / Doceria",
            "regiao_administrativa": "Águas Claras",
            "endereco": "Av. Castanheiras 100",
            "lat": -15.834,
            "lng": -48.026,
            "custo_medio_rs": 28.0,
            "horario_funcionamento": "Todos os dias: 08h às 22h",
            "vibes": ["Calmo / Bom para Conversar"],
            "resumo_sensorial": (
                "Cafeteria tranquila com opção vegetariana, sem glúten, zero lactose e rampa acessível."
            ),
            "fonte_tipo": "tiktok",
            "tiktok_url": "https://www.tiktok.com/@teste/video/2",
            "autor_tiktok": "@teste",
            "data_publicacao": "02/11/2026",
        },
        {
            "id": "aud_3",
            "nome": "Parque Cultural Ceilândia",
            "tipo_de_role": "Ao Ar Livre / Parque",
            "regiao_administrativa": "Ceilândia",
            "endereco": "QNN 12 Área Especial",
            "lat": -15.815,
            "lng": -48.105,
            "custo_medio_rs": 0.0,
            "gratuito": True,
            "horario_funcionamento": "Todos os dias: 06h às 20h",
            "vibes": ["Calmo / Bom para Conversar", "Baratinho"],
            "resumo_sensorial": (
                "Parque público com quiosque vegetariano, sem glúten, zero lactose e acessibilidade total."
            ),
            "fonte_tipo": "ibram",
            "atribuicao": "Instituto Brasília Ambiental (IBRAM-DF)",
            "verificado_em": "2026-12-04",
        },
        {
            "id": "aud_4_parcial",
            "nome": "Espaço Simples do Taguá",
            "tipo_de_role": "Restaurante / Gastronomia",
            "regiao_administrativa": "Taguatinga",
            "endereco": "QNB 11 Lote 4",
            "lat": -15.828,
            "lng": -48.052,
            "custo_medio_rs": 30.0,
            "horario_funcionamento": "Todos os dias: 11h às 22h",
            "vibes": ["Calmo / Bom para Conversar"],
            "resumo_sensorial": "Ambiente tranquilo com almoço caseiro.",
            "fonte_tipo": "tiktok",
            "tiktok_url": "https://www.tiktok.com/@teste/video/4",
            "autor_tiktok": "@teste",
            "data_publicacao": "03/11/2026",
        },
    ]


def test_auditoria_zero_vazamento_rnf02_em_todos_os_canais(monkeypatch, tmp_path: Path, caplog):
    """Audita zero vazamento de tetos, origens, restrições privadas, PII e tokens em todas as camadas."""
    monkeypatch.delenv("OFFLINE", raising=False)
    busca_vetorial.limpar_cache()

    membros_isca = [
        {
            "nome": "Marina",
            "origem": "Ceilândia QNM 18",
            "horarios": "sábado das 13h às 19h",
            "teto": "83",
            "preferencias": "café calmo, sou vegetariana, vou de metrô",
        },
        {
            "nome": "Otávio",
            "origem": "Águas Claras perto da estação",
            "horarios": "sábado das 13h às 19h",
            "teto": "97",
            "preferencias": "restaurante, sou celíaco sem glúten, vou de metrô",
        },
        {
            "nome": "Lídia",
            "origem": "Asa Sul SQS 308",
            "horarios": "sábado das 14h às 19h",
            "teto": "129",
            "preferencias": "parque tranquilo, intolerância a lactose e cadeirante acessibilidade, vou de carro",
        },
    ]
    tetos_proibidos = ("83", "97", "129")
    segredos_proibidos = [
        "Ceilândia QNM 18", "QNM 18", "SQS 308", "Asa Sul SQS 308", "Águas Claras perto da estação",
        "vegetariana", "celíaco", "celiaco", "sem glúten", "sem gluten",
        "intolerância a lactose", "intolerancia a lactose", "cadeirante",
        "marina.pix.secreta@exemplo.com", "SenhaSuperSecreta99!",
    ]

    sessao_espia = _SessaoLLMEspia()
    cliente_llm = ClienteLLM(sessao=sessao_espia, chave="sk-or-espia-rnf02")
    lugares = _lugares_auditoria_rnf02()

    # Espiona o estado final e cofre do grafo LangGraph para validar dados_privados_no_estado + serializar_estado
    captura_grafo: dict = {}
    original_executar = grafo_mod.executar

    def _espionar_grafo(cofre, cli, **kwargs):
        final = original_executar(cofre, cli, **kwargs)
        captura_grafo["final"] = final
        captura_grafo["cofre"] = cofre
        return final

    monkeypatch.setattr(grafo_mod, "executar", _espionar_grafo)
    from src.salas import gerenciador_salas as gs_mod
    monkeypatch.setattr(gs_mod, "executar", _espionar_grafo)

    db_path = tmp_path / "e2e_rnf02.db"
    with caplog.at_level(logging.INFO):
        with _montar_servidor_persistente(
            db_path,
            cliente_llm=cliente_llm,
            lugares=lugares,
            usar_multiagente=True,
        ) as (client, _g, _auth, _cli, _tr):
            r_cad = client.post(
                "/api/auth/cadastro",
                json={
                    "nome": "Marina",
                    "email": "marina.auth.rnf02@exemplo.com",
                    "senha": "SenhaSuperSecreta99!",
                    "maior_de_idade": True,
                },
            )
            assert r_cad.status_code == 201

            r_sala = client.post(
                "/api/salas",
                json={"nome_role": "Auditoria Sigilo", "organizador": "Marina", "maior_de_idade": True},
            )
            codigo, tok_org = r_sala.json()["codigo"], r_sala.json()["token_organizador"]

            pessoas = [
                _entrar_e_confirmar(client, codigo, **m)
                for m in membros_isca
            ]

            r_sug = client.post(f"/api/salas/{codigo}/gerar-sugestoes", headers={"X-Token": tok_org})
            assert r_sug.status_code == 200, r_sug.text
            painel = r_sug.json()
            assert painel["motor"] == "multiagente_langgraph"
            assert len(painel["sugestoes"]) == 3

            # Vota e fecha para auditar também resultado/resumo_whatsapp
            for p in pessoas:
                client.post(
                    f"/api/salas/{codigo}/votar",
                    headers={"X-Token": p["token"]},
                    json={"participante_id": p["id"], "opcoes": [painel["sugestoes"][0]["id"]]},
                )
            painel_final = client.get(f"/api/salas/{codigo}").json()
            assert painel_final["status"] == "orquestrado"

            # Despesa pós-rolê com chave Pix sensível
            client.post(
                f"/api/salas/{codigo}/despesas",
                headers={"X-Token": pessoas[0]["token"]},
                json={"valor_total_rs": "90.00", "chave_pix": "marina.pix.secreta@exemplo.com"},
            )
            painel_pos_desp = client.get(f"/api/salas/{codigo}").json()

    # 1. Painéis públicos e cartões sem nenhum segredo nem restrição privada
    for p_pub in (painel, painel_final, painel_pos_desp):
        assert sla_mod.auditar_painel_rnf02(p_pub, membros_isca) == []
        texto_pub = json.dumps(p_pub, ensure_ascii=False)
        texto_pub_sem_tempos = re.sub(r'"tempo_(?:medio|maximo)_chegada_min":\s*\d+|~\d+\s*min', "", texto_pub)
        for teto_p in tetos_proibidos:
            assert not re.search(rf"(?<![\w.%]){teto_p}(?:[.,]00?)?(?![\w.%])", texto_pub_sem_tempos), (
                f"Teto {teto_p} vazou no painel público"
            )
        for segredo_txt in segredos_proibidos:
            assert segredo_txt not in texto_pub, f"Vazamento no painel público: {segredo_txt}"

    # 2. Payloads enviados ao LLM (sessão espiã) sem dados privados
    assert sessao_espia.payloads
    for payload in sessao_espia.payloads:
        texto_llm = json.dumps([m for m in payload["messages"] if m["role"] != "system"], ensure_ascii=False)
        for m in membros_isca:
            assert not re.search(rf"\b{re.escape(m['nome'])}\b", texto_llm)
            assert not re.search(rf"\b{re.escape(m['teto'])}\b", texto_llm)
        # No perfil anônimo do grupo (fora dos nomes dos documentos da base), nenhuma RA de origem aparece
        m_perfil = re.search(
            r'<dados origem="perfil_anonimo_do_grupo" marca="(\w+)">\n(.*?)\n</dados marca="\1">',
            texto_llm,
            re.DOTALL,
        )
        if m_perfil:
            for origem_ra in ("Ceilândia", "Águas Claras", "Asa Sul"):
                assert origem_ra not in m_perfil.group(2)
        for termo in ("Ceilândia QNM 18", "QNM 18", "SQS 308", "Águas Claras perto", "celíaco", "celiaco", "cadeirante"):
            assert termo not in texto_llm, f"Vazamento para o LLM: {termo}"

    # 3. Estado interno do grafo + serialização estrita
    assert dados_privados_no_estado(captura_grafo["final"], captura_grafo["cofre"]) == []
    assert serializar_estado(captura_grafo["final"], captura_grafo["cofre"])

    # 4. Logs capturados sem dados pessoais/segredos
    texto_logs = caplog.text
    for teto_p in tetos_proibidos:
        assert not re.search(rf"(?<![\w.%]){teto_p}(?:[.,]00?)?(?![\w.%])", texto_logs), (
            f"Teto {teto_p} vazou em logs"
        )
    for segredo_txt in segredos_proibidos:
        assert segredo_txt not in texto_logs, f"Vazamento em logs: {segredo_txt}"

    # 5. Fallback determinístico (usar_multiagente=False) com lugar sem evidência de restrição:
    # nunca deve vazar "sem glúten", "sem lactose", "acessibilidade" etc. na explicação pública
    db_fb = tmp_path / "e2e_rnf02_fb.db"
    with _montar_servidor_persistente(
        db_fb,
        lugares=[lugares[3]],
        usar_multiagente=False,
    ) as (client_fb, _gfb, _afb, _clifb, _trfb):
        rs = client_fb.post(
            "/api/salas",
            json={"nome_role": "Fallback Sigilo", "organizador": "Marina", "maior_de_idade": True},
        )
        cod_fb, tok_fb = rs.json()["codigo"], rs.json()["token_organizador"]
        for m in membros_isca:
            _entrar_e_confirmar(client_fb, cod_fb, **m)
        p_fb = client_fb.post(f"/api/salas/{cod_fb}/gerar-sugestoes", headers={"X-Token": tok_fb}).json()
        assert p_fb["motor"] == "regras"
        explicacao = p_fb["sugestoes"][0]["explicacao"]
        assert "preferências do grupo" in explicacao
        for termo_restricao in ("vegetariana", "glúten", "lactose", "acessibilidade"):
            assert termo_restricao not in explicacao.lower()


def test_rnf02_hardening_sanitizar_pedido_explicacao_e_varrer_cartao():
    """Confere diretamente as correções RNF-02 em pessoal, sugestoes e validacao."""
    # 1. sanitizar_pedido remove RA mesmo com pontuação, quadras, restrições privadas e aperto financeiro
    sanitizado = pessoal.sanitizar_pedido(
        "Quero bar em Taguatinga, perto da SQS 308! Sou celíaco, sem lactose, sem grana, com a Rafaela",
        ["Rafaela"],
    )
    for proibido in ("taguatinga", "sqs", "celiaco", "lactose", "sem grana", "rafaela", "308"):
        assert proibido not in sanitizado
    assert "bar" in sanitizado

    # 2. _explicacao nunca expõe o nome específico de restrições faltantes
    jc = JanelaComum(datetime(2026, 12, 12, 14, 0), datetime(2026, 12, 12, 18, 0), frozenset({"a", "b"}), 2)
    exp = _explicacao(jc, [], True, 1, 2, "Restaurante / Gastronomia", "aberto", ["opção sem glúten", "acessibilidade"])
    assert "sem glúten" not in exp and "acessibilidade" not in exp
    assert "confirme atendimento às preferências do grupo no local" in exp

    # 3. varrer_cartao bloqueia exposição de restrição atribuída a pessoa e libera fato neutro do local
    cofre = Cofre(
        membros={
            "m1": Membro(
                id="m1",
                usuario="u1",
                nome="Carlos",
                perfil=interpretar_campos("Guará", "sábado à noite", "80", "restaurante", agora=AGORA_E2E),
            )
        },
        janelas=[],
        agora=AGORA_E2E,
        lugares={},
        store=None,
    )
    assert "restricao" in validacao.varrer_cartao("Ótimo para quem é celíaco curtir.", cofre, "Plano Piloto")
    assert "restricao" in validacao.varrer_cartao("Ideal para o amigo cadeirante.", cofre, "Plano Piloto")
    assert validacao.varrer_cartao("Cardápio com opção vegetariana.", cofre, "Plano Piloto") == []


# ------------------------------------------------------------------ 3. SLA RNF-14 e utilitário de benchmark

def test_medir_sla_multiagente_calculo_percentis_e_execucao_offline(monkeypatch, tmp_path: Path):
    """Valida cálculo de p50/p90 e execução offline do script de SLA no CI sem rede."""
    monkeypatch.setenv("OFFLINE", "1")
    busca_vetorial.limpar_cache()

    assert sla_mod.calcular_percentil([10.0, 20.0, 30.0, 40.0, 50.0], 50.0) == 30.0
    assert sla_mod.calcular_percentil([10.0, 20.0, 30.0, 40.0, 50.0], 90.0) == 46.0

    resumo = sla_mod.resumir_latencias([5.0, 10.0, 15.0])
    assert resumo["p50_s"] == 10.0
    assert resumo["p90_s"] == 14.0
    assert resumo["dentro_sla_p90"] is True

    saida_json = tmp_path / "sla_offline.json"
    saida_md = tmp_path / "sla_offline.md"
    relatorio = sla_mod.executar_benchmark(
        rodadas=2,
        offline=True,
        busca="lexica",
        saida_json=saida_json,
        saida_md=saida_md,
    )
    assert relatorio["modo"] == "offline_regras"
    assert relatorio["resumo"]["rodadas"] == 2
    assert relatorio["resumo"]["zero_vazamento_rnf02"] is True
    assert relatorio["resumo"]["dentro_sla_p90"] is True
    assert saida_json.exists() and saida_md.exists()

    # Garante que ClienteLLM.json respeita tentativas=1 e timeout_s específico
    chamadas_sessao: list[float | None] = []

    class _SessaoTimeout:
        def post(self, url, json=None, timeout=None, headers=None):  # noqa: A002
            chamadas_sessao.append(timeout)
            raise ValueError("falha simulada")

    cli_uma = ClienteLLM(sessao=_SessaoTimeout(), chave="sk-or-teste")
    with pytest.raises(Exception):
        cli_uma.json("juiz_comunicacao", "sys", "usr", {"type": "object"}, timeout_s=13.5, tentativas=1)
    assert chamadas_sessao == [13.5]

    # Garante que auditar_painel_rnf02 permite RA do próprio cartão mas bloqueia vazamento em outro cartão
    membros_guara = (
        {
            "nome": "Clara",
            "origem": "Guará",
            "horarios": "sábado das 14h às 18h",
            "teto": "87",
            "preferencias": "café tranquilo ou parque ecológico, vou de Uber",
        },
    )
    painel_ok = {
        "organizador": "Rafaela",
        "participantes": [{"id": "p1", "nome": "Clara", "preencheu": True}],
        "avisos": [],
        "janela_escolhida": {"horario": "sáb 14h–18h", "quantos_podem": "1 de 1 podem"},
        "sugestoes": [
            {
                "id": "B",
                "nome": "Parque do Guará",
                "ra": "Guará",
                "regiao_administrativa": "Guará",
                "titulo": "Parque tranquilo no Guará",
                "resumo_acesso": "Fica em área verde central.",
                "por_que_combina": "Combina com o grupo.",
                "explicacao": "Aberto no horário.",
            }
        ],
    }
    assert sla_mod.auditar_painel_rnf02(painel_ok, membros_guara) == []

    painel_vazado = {
        **painel_ok,
        "sugestoes": [
            {
                "id": "A",
                "nome": "Calmaria Café",
                "ra": "Plano Piloto",
                "regiao_administrativa": "Plano Piloto (Asa Sul)",
                "titulo": "Café tranquilo",
                "resumo_acesso": "Bom para quem vem do Guará.",
                "por_que_combina": "Combina com o grupo.",
                "explicacao": "Aberto.",
            }
        ],
    }
    assert sla_mod.auditar_painel_rnf02(painel_vazado, membros_guara) == ["origem_vazada:Clara:Guará"]


def test_no_validacao_textos_respeita_orcamento_sla_no_juiz(monkeypatch):
    """Garante que `prazo_sla_s` evita chamar o juiz LLM quando restam < 5 s e não aplica piso de 12 s."""
    monkeypatch.delenv("OFFLINE", raising=False)
    busca_vetorial.limpar_cache()

    class _SessaoSLASpy(_SessaoLLMEspia):
        def __init__(self):
            super().__init__()
            self.chamadas: list[tuple[str, float | None]] = []

        def post(self, url, json=None, timeout=None, headers=None):  # noqa: A002
            agente = (json or {}).get("response_format", {}).get("json_schema", {}).get("name", "")
            self.chamadas.append((agente, timeout))
            return super().post(url, json=json, timeout=timeout, headers=headers)

    dados_sala = {
        "codigo": "SLA-JUIZ",
        "agora": AGORA_E2E,
        "membros": [
            {
                "nome": "Marina",
                "origem": "Ceilândia QNM 18",
                "horarios": "sábado das 13h às 19h",
                "teto": "83",
                "preferencias": "café calmo, sou vegetariana, vou de metrô",
            },
            {
                "nome": "Otávio",
                "origem": "Águas Claras perto da estação",
                "horarios": "sábado das 13h às 19h",
                "teto": "97",
                "preferencias": "restaurante, sou celíaco sem glúten, vou de metrô",
            },
            {
                "nome": "Lídia",
                "origem": "Asa Sul SQS 308",
                "horarios": "sábado das 14h às 19h",
                "teto": "129",
                "preferencias": "parque tranquilo, intolerância a lactose e cadeirante acessibilidade, vou de carro",
            },
        ],
    }
    lugares = _lugares_auditoria_rnf02()

    # Caso A: orçamento esgotado (0.0 s) -> cai direto no juiz determinístico sem chamar LLM
    from src.telemetria.metricas_operacionais import metricas_operacionais

    juiz_antes = metricas_operacionais.snapshot()["juiz"]
    sessao_esgotado = _SessaoSLASpy()
    cli_esgotado = ClienteLLM(sessao=sessao_esgotado, chave="sk-or-teste", offline=False)
    cofre_esgotado = grafo_mod.cofre_dos_dados(dados_sala, lugares=lugares)
    final_esgotado = grafo_mod.executar(
        cofre_esgotado, cli_esgotado, busca="lexica", incluir_base_aberta=False, prazo_sla_s=0.0
    )
    assert final_esgotado["resultado_final_cartoes"]
    assert all(nome != "juiz_comunicacao" for nome, _ in sessao_esgotado.chamadas)
    msgs_validacao = [m["texto"] for m in final_esgotado["mensagens"] if m.get("de") == "Validação"]
    assert any("(regras)" in txt for txt in msgs_validacao)
    # Issue #225: o pulo por deadline entra no contador separado, sem virar tentativa
    juiz_depois = metricas_operacionais.snapshot()["juiz"]
    assert juiz_depois["pulados_por_motivo"]["deadline"] > juiz_antes["pulados_por_motivo"]["deadline"]
    assert juiz_depois["pulados_total"] > juiz_antes["pulados_total"]
    assert juiz_depois["avaliacoes_total"] == juiz_antes["avaliacoes_total"]

    # Caso B: orçamento restante entre 5 s e 10 s -> chama juiz LLM com timeout <= restante (sem piso de 12 s)
    sessao_curto = _SessaoSLASpy()
    cli_curto = ClienteLLM(sessao=sessao_curto, chave="sk-or-teste", offline=False)
    cofre_curto = grafo_mod.cofre_dos_dados({**dados_sala, "codigo": "SLA-JUIZ-CURTO"}, lugares=lugares)
    final_curto = grafo_mod.executar(
        cofre_curto, cli_curto, busca="lexica", incluir_base_aberta=False, prazo_sla_s=10.0
    )
    assert final_curto["resultado_final_cartoes"]
    chamadas_juiz = [t for nome, t in sessao_curto.chamadas if nome == "juiz_comunicacao"]
    assert len(chamadas_juiz) == 1
    assert chamadas_juiz[0] is not None
    assert 5.0 <= chamadas_juiz[0] <= 10.0


def test_medir_sla_multiagente_main_codigo_saida_e_cotacao(monkeypatch, tmp_path: Path):
    """Garante reutilização de COTACAO_USD_BRL e falha no código de saída quando p90 estoura 60 s."""
    from src.rag.llm_pura import COTACAO_USD_BRL

    assert sla_mod.COTACAO_USD_BRL == COTACAO_USD_BRL

    def _rodar_main(zero_rnf02: bool, dentro_sla: bool) -> int:
        monkeypatch.setattr(
            sla_mod,
            "executar_benchmark",
            lambda **kwargs: {
                "modo": "offline_regras",
                "resumo": {
                    "rodadas": 5,
                    "p50_s": 39.0 if dentro_sla else 58.0,
                    "p90_s": 45.0 if dentro_sla else 72.0,
                    "max_s": 46.0 if dentro_sla else 80.0,
                    "dentro_sla_p90": dentro_sla,
                    "zero_vazamento_rnf02": zero_rnf02,
                    "total_chamadas_llm": 10,
                    "total_falhas_llm": 0,
                },
            },
        )
        return sla_mod.main(["--sem-md", "--saida-json", str(tmp_path / "sla.json")])

    assert _rodar_main(True, True) == 0
    assert _rodar_main(True, False) == 1
    assert _rodar_main(False, True) == 1
