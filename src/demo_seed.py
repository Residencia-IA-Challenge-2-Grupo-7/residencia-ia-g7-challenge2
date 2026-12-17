"""Modo Demo para portfólio: cria conta demo e 3 salas prontas em memória (sem custo de LLM).

Ativado por padrão na branch `demo` (`ROLES_MODO_DEMO=1`). Permite que qualquer visitante
entre com 1 clique na conta demo e teste o fluxo completo do Orquestrador de Rolês
(preenchimento dos 4 campos, votação e resultado + divisão Pix) sem depender de outras pessoas.
"""
from __future__ import annotations

import logging
import os
import secrets
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.auth.rotas import GerenciadorAuth
    from src.salas.gerenciador_salas import GerenciadorSalas

logger = logging.getLogger("orquestrador.demo")

DEMO_EMAIL = "demo@orquestrador.app"
DEMO_NOME = "Visitante Demo"
DEMO_BAIRRO = "Asa Norte"
DEMO_TRANSPORTE = "Uber / 99"

_demo_credenciais: dict[str, dict[str, str]] = {}


def modo_demo_ativo() -> bool:
    """Retorna True quando o modo demo está habilitado via `ROLES_MODO_DEMO` (padrão '1' na branch demo)."""
    valor = os.environ.get("ROLES_MODO_DEMO", "1").strip().lower()
    return valor in {"1", "true", "sim", "yes", "on"}


def _garantir_usuario_demo(auth: GerenciadorAuth):
    existente = auth._repo.obter_por_email(DEMO_EMAIL)
    if existente is not None:
        return existente
    senha_aleatoria = secrets.token_urlsafe(18)
    usuario, _token = auth.cadastrar(
        nome=DEMO_NOME,
        email=DEMO_EMAIL,
        senha=senha_aleatoria,
        maior_de_idade=True,
        bairro_padrao=DEMO_BAIRRO,
        transporte_padrao=DEMO_TRANSPORTE,
    )
    return usuario


def garantir_ambiente_demo(auth: GerenciadorAuth, gerenciador: GerenciadorSalas) -> dict[str, dict[str, str]]:
    """Garante que a conta demo e as 3 salas de exemplo existam e retorna suas credenciais."""
    usuario = _garantir_usuario_demo(auth)
    from src.auth.repositorio import PAPEL_ORGANIZADOR
    from src.salas.gerenciador_salas import chave_usuario_auth

    usuario_chave = chave_usuario_auth(usuario.id)

    # Verifica se as salas já foram semeadas e ainda existem no repositório
    salas_atuais = auth._repo.listar_salas(usuario.id, limite=None)
    codigos_vivos = [s["codigo"] for s in salas_atuais if gerenciador.repo.obter(s["codigo"]) is not None]
    if len(codigos_vivos) >= 3 and all(c in _demo_credenciais for c in codigos_vivos):
        return dict(_demo_credenciais)

    _demo_credenciais.clear()

    # 1) Sala em coleta: 2 amigos já responderam; visitante demo preenche os 4 campos e gera sugestões
    sala1, tok_org1 = gerenciador.criar_sala(
        nome_role="Happy Hour da Firma (Demo)",
        organizador=DEMO_NOME,
        maior_de_idade=True,
    )
    p_lucas, tok_lucas = gerenciador.entrar(
        sala1.codigo,
        nome="Lucas",
        maior_de_idade=True,
        origem="Águas Claras",
        horarios="Sexta depois das 19h ou sábado à tarde",
        teto="80",
        preferencias="Barzinho animado, vou de metrô",
    )
    gerenciador.confirmar(sala1.codigo, p_lucas.id, tok_lucas)

    p_mari, tok_mari = gerenciador.entrar(
        sala1.codigo,
        nome="Mariana",
        maior_de_idade=True,
        origem="Asa Sul",
        horarios="Sexta a partir das 18h30 ou sábado depois das 17h",
        teto="70",
        preferencias="Bar ou petiscaria, vou de Uber",
    )
    gerenciador.confirmar(sala1.codigo, p_mari.id, tok_mari)

    auth._repo.vincular_sala(usuario.id, sala1.codigo, PAPEL_ORGANIZADOR, auth._relogio())
    _demo_credenciais[sala1.codigo] = {
        "token_organizador": tok_org1,
        "nome_sugerido": DEMO_NOME,
    }

    # 2) Sala em votação: sugestões já geradas e 2 amigos já votaram; visitante demo vota e vê o resultado
    sala2, tok_org2 = gerenciador.criar_sala(
        nome_role="Sexta no Plano Piloto (Demo)",
        organizador=DEMO_NOME,
        maior_de_idade=True,
    )
    p_demo2, tok_demo2 = gerenciador.entrar(
        sala2.codigo,
        nome=DEMO_NOME,
        maior_de_idade=True,
        origem="Asa Norte",
        horarios="Sexta depois das 19h ou sábado à noite",
        teto="90",
        preferencias="Barzinho, música ao vivo ou pub, vou de Uber",
        usuario_chave=usuario_chave,
    )
    gerenciador.confirmar(sala2.codigo, p_demo2.id, tok_demo2)

    p_bia, tok_bia = gerenciador.entrar(
        sala2.codigo,
        nome="Bia",
        maior_de_idade=True,
        origem="Sudoeste",
        horarios="Sexta após 19h ou sábado o dia todo",
        teto="75",
        preferencias="Comida boa e drinks, vou de carro",
    )
    gerenciador.confirmar(sala2.codigo, p_bia.id, tok_bia)

    p_rafa, tok_rafa = gerenciador.entrar(
        sala2.codigo,
        nome="Rafael",
        maior_de_idade=True,
        origem="Guará",
        horarios="Sexta depois das 18h30",
        teto="65",
        preferencias="Ambiente descontraído, vou de metrô/Uber",
    )
    gerenciador.confirmar(sala2.codigo, p_rafa.id, tok_rafa)

    painel2 = gerenciador.gerar_sugestoes(sala2.codigo, tok_org2)
    sugestoes2 = painel2.get("sugestoes") or []
    if sugestoes2:
        op_a = sugestoes2[0]["id"]
        op_b = sugestoes2[1]["id"] if len(sugestoes2) > 1 else op_a
        gerenciador.votar(sala2.codigo, p_bia.id, tok_bia, [op_a])
        gerenciador.votar(sala2.codigo, p_rafa.id, tok_rafa, [op_b])

    auth._repo.vincular_sala(usuario.id, sala2.codigo, PAPEL_ORGANIZADOR, auth._relogio())
    _demo_credenciais[sala2.codigo] = {
        "token_organizador": tok_org2,
        "participante_id": p_demo2.id,
        "token": tok_demo2,
        "nome_sugerido": DEMO_NOME,
    }

    # 3) Sala orquestrada (resultado + pós-rolê + divisão Pix pronta)
    sala3, tok_org3 = gerenciador.criar_sala(
        nome_role="Brunch de Domingo (Demo)",
        organizador=DEMO_NOME,
        maior_de_idade=True,
    )
    p_demo3, tok_demo3 = gerenciador.entrar(
        sala3.codigo,
        nome=DEMO_NOME,
        maior_de_idade=True,
        origem="Asa Norte",
        horarios="Domingo de manhã ou sábado de manhã",
        teto="70",
        preferencias="Café, brunch ou padaria artesanal, vou de Uber",
        usuario_chave=usuario_chave,
    )
    gerenciador.confirmar(sala3.codigo, p_demo3.id, tok_demo3)

    p_camila, tok_camila = gerenciador.entrar(
        sala3.codigo,
        nome="Camila",
        maior_de_idade=True,
        origem="Lago Sul",
        horarios="Domingo das 9h às 14h",
        teto="90",
        preferencias="Café especial e doces, vou de carro",
    )
    gerenciador.confirmar(sala3.codigo, p_camila.id, tok_camila)

    p_pedro, tok_pedro = gerenciador.entrar(
        sala3.codigo,
        nome="Pedro",
        maior_de_idade=True,
        origem="Asa Sul",
        horarios="Domingo das 10h às 13h",
        teto="60",
        preferencias="Brunch tranquilo, vou de bicicleta/Uber",
    )
    gerenciador.confirmar(sala3.codigo, p_pedro.id, tok_pedro)

    painel3 = gerenciador.gerar_sugestoes(sala3.codigo, tok_org3)
    sugestoes3 = painel3.get("sugestoes") or []
    if sugestoes3:
        op_a3 = sugestoes3[0]["id"]
        gerenciador.votar(sala3.codigo, p_demo3.id, tok_demo3, [op_a3])
        gerenciador.votar(sala3.codigo, p_camila.id, tok_camila, [op_a3])
        gerenciador.votar(sala3.codigo, p_pedro.id, tok_pedro, [op_a3])
    else:
        gerenciador.fechar_votacao(sala3.codigo, tok_org3)

    try:
        gerenciador.lancar_despesa(
            sala3.codigo,
            tok_org3,
            valor_total_rs="150.00",
            chave_pix="demo@orquestrador.app",
            pagador_participante_id=p_demo3.id,
            descricao="Conta do brunch (cafés, pães e sucos)",
        )
    except Exception as exc:
        logger.warning("Aviso ao semear despesa demo na sala %s: %s", sala3.codigo, exc)

    auth._repo.vincular_sala(usuario.id, sala3.codigo, PAPEL_ORGANIZADOR, auth._relogio())
    _demo_credenciais[sala3.codigo] = {
        "token_organizador": tok_org3,
        "participante_id": p_demo3.id,
        "token": tok_demo3,
        "nome_sugerido": DEMO_NOME,
    }

    logger.info(
        "Ambiente demo inicializado com 3 salas (%s, %s, %s).",
        sala1.codigo,
        sala2.codigo,
        sala3.codigo,
    )
    return dict(_demo_credenciais)
