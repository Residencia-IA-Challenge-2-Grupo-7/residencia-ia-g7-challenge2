"""Trava o que a auditoria de release (#139) corrigiu e produziu.

- O botão "Mostrar/Ocultar" da senha tinha 20px de altura (auditoria em
  produção, 10/12): alvo de toque mínimo de 44×44px, WCAG 2.5.8.
- Os artefatos finais da Semana 7 (slides e roteiro do vídeo backup)
  precisam existir junto do roteiro de demonstração.
"""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def test_botao_mostrar_senha_tem_alvo_minimo_de_44px():
    css = (RAIZ / "frontend" / "src" / "styles" / "theme.css").read_text(encoding="utf-8")
    bloco = re.search(r"\.password-toggle-btn\s*\{([^}]*)\}", css)
    assert bloco, ".password-toggle-btn não encontrado no CSS"
    regra = bloco.group(1)
    assert "min-height: 44px" in regra
    assert "min-width: 44px" in regra


def test_artefatos_finais_da_semana7_existem_e_sao_referenciados():
    slides = RAIZ / "docs" / "entregas" / "semana-07" / "slides.md"
    video = RAIZ / "docs" / "entregas" / "semana-07" / "roteiro-video-backup.md"
    assert slides.is_file() and video.is_file()
    roteiro = (RAIZ / "docs" / "entregas" / "roteiro-demo-e-checklist-release.md").read_text(
        encoding="utf-8")
    assert "semana-07/slides.md" in roteiro
    assert "semana-07/roteiro-video-backup.md" in roteiro
    # A validação de produção registrada é um retrato datado: tem de dizer
    # quando foi tirada, senão vira número órfão no próximo release.
    assert "10/12/2026" in roteiro
