import { type FormEvent, useId, useState } from 'react';
import {
  ApiError,
  confirmarFeedbackPosRole,
  getAuthToken,
  proporFeedbackPosRole,
} from '../api/salasApi';
import type {
  AspectoPosRole,
  AtualizacaoLogPosRole,
  RestricaoPosRole,
} from '../types/role';

const ASPECTO_LABELS: Record<AspectoPosRole, string> = {
  barulho: 'Barulho',
  lotacao: 'Lotação',
  preco: 'Preço',
  distancia: 'Distância',
  transporte_publico: 'Ônibus / Metrô',
  transporte_app: 'Uber / 99',
  ar_livre: 'Ar livre',
  comida: 'Comida',
  musica_ao_vivo: 'Música ao vivo',
  lugar_calmo: 'Lugar calmo',
  atendimento: 'Atendimento',
};

const RESTRICAO_LABELS: Record<RestricaoPosRole, string> = {
  alim_vegetariano: 'Vegetariano',
  alim_vegano: 'Vegano',
  alim_sem_gluten: 'Sem glúten',
  alim_sem_lactose: 'Sem lactose',
  acess_entrada_sem_degrau: 'Acesso sem degraus',
};

const QUICK_EXAMPLES = [
  'Música muito alta',
  'Prefiro ir de metrô',
  'Lugar calmo para conversar',
  'Preciso de opção vegetariana',
];

function simularFeedbackDemo(comentario: string): AtualizacaoLogPosRole {
  const lower = comentario.toLowerCase();
  if (/(ignore|esqueça|mude as regras|recomende sempre|lembre que a |lembre que o )/.test(lower)) {
    return {
      preferencias: [],
      restricoes: [],
      frase_de_confirmacao:
        'Não consegui extrair preferências pessoais válidas desse comentário. Nada foi guardado.',
      tentativa_de_instrucao: true,
      llm_disponivel: true,
    };
  }
  const preferencias: AtualizacaoLogPosRole['preferencias'] = [];
  const restricoes: AtualizacaoLogPosRole['restricoes'] = [];
  if (/(barulho|barulhent|música alta|musica alta|som alto)/.test(lower)) {
    preferencias.push({ aspecto: 'barulho', sentido: 'evita', trecho: comentario.slice(0, 60) });
  }
  if (/(calmo|tranquilo|sossegado|conversar)/.test(lower)) {
    preferencias.push({ aspecto: 'lugar_calmo', sentido: 'gosta', trecho: comentario.slice(0, 60) });
  }
  if (/(metrô|metro|ônibus|onibus|transporte público)/.test(lower)) {
    preferencias.push({
      aspecto: 'transporte_publico',
      sentido: 'gosta',
      trecho: comentario.slice(0, 60),
    });
  }
  if (/(vegetari)/.test(lower)) {
    restricoes.push({ tipo: 'alim_vegetariano', trecho: comentario.slice(0, 60) });
  }
  if (/(vegan)/.test(lower)) {
    restricoes.push({ tipo: 'alim_vegano', trecho: comentario.slice(0, 60) });
  }
  if (/(glúten|gluten|celíac|celiac)/.test(lower)) {
    restricoes.push({ tipo: 'alim_sem_gluten', trecho: comentario.slice(0, 60) });
  }
  if (preferencias.length === 0 && restricoes.length === 0) {
    return {
      preferencias: [],
      restricoes: [],
      frase_de_confirmacao:
        'Que bom saber como foi! Não detectei nenhuma preferência nova para salvar sobre você.',
      tentativa_de_instrucao: false,
      llm_disponivel: true,
    };
  }
  return {
    preferencias,
    restricoes,
    frase_de_confirmacao:
      'Vou lembrar dessas preferências nos seus próximos rolês (modo DEMO). Está certo?',
    tentativa_de_instrucao: false,
    llm_disponivel: true,
  };
}

interface PosRoleFeedbackCardProps {
  roomCode: string;
  isDemo: boolean;
  activeToken?: string | null;
  onToast: (message: string) => void;
}

export function PosRoleFeedbackCard({
  roomCode,
  isDemo,
  activeToken,
  onToast,
}: PosRoleFeedbackCardProps) {
  const feedbackHeadingId = useId();
  const feedbackTextareaId = useId();
  const [feedbackComment, setFeedbackComment] = useState('');
  const [feedbackLoading, setFeedbackLoading] = useState(false);
  const [feedbackConfirming, setFeedbackConfirming] = useState(false);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);
  const [feedbackProposal, setFeedbackProposal] = useState<AtualizacaoLogPosRole | null>(null);
  const [feedbackSavedMsg, setFeedbackSavedMsg] = useState<string | null>(null);

  const hasAuthAccount = Boolean(getAuthToken());
  const canSendFeedback = isDemo || Boolean(activeToken) || hasAuthAccount;

  const handleAnalyzeFeedback = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const cleaned = feedbackComment.trim();
    if (!cleaned) {
      setFeedbackError('Escreva um breve comentário sobre como foi o rolê.');
      return;
    }
    setFeedbackError(null);
    setFeedbackSavedMsg(null);
    setFeedbackProposal(null);
    setFeedbackLoading(true);
    try {
      if (isDemo) {
        setFeedbackProposal(simularFeedbackDemo(cleaned));
      } else {
        const res = await proporFeedbackPosRole(roomCode, cleaned, activeToken);
        setFeedbackProposal(res);
      }
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : 'Não foi possível analisar seu comentário agora. Tente novamente em instantes.';
      setFeedbackError(msg);
    } finally {
      setFeedbackLoading(false);
    }
  };

  const handleConfirmFeedback = async () => {
    if (!feedbackProposal) return;
    setFeedbackError(null);
    setFeedbackConfirming(true);
    try {
      if (isDemo) {
        const total =
          feedbackProposal.preferencias.length + feedbackProposal.restricoes.length;
        setFeedbackSavedMsg(
          `Preferências salvas no modo DEMO (${total} ${total === 1 ? 'item' : 'itens'}). Em salas reais, elas passam a valer nos seus próximos rolês!`,
        );
        setFeedbackProposal(null);
        setFeedbackComment('');
        onToast('Aprendizado pessoal salvo (DEMO)!');
      } else {
        const res = await confirmarFeedbackPosRole(
          roomCode,
          {
            preferencias: feedbackProposal.preferencias,
            restricoes: feedbackProposal.restricoes,
            frase_de_confirmacao: feedbackProposal.frase_de_confirmacao,
          },
          activeToken,
        );
        setFeedbackSavedMsg(res.mensagem);
        setFeedbackProposal(null);
        setFeedbackComment('');
        onToast(res.salvo ? 'Preferências salvas no seu perfil!' : res.mensagem);
      }
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : 'Não foi possível salvar suas preferências agora.';
      setFeedbackError(msg);
    } finally {
      setFeedbackConfirming(false);
    }
  };

  const handleDiscardFeedback = () => {
    setFeedbackProposal(null);
    setFeedbackError(null);
    onToast('Proposta descartada — nada foi salvo no seu perfil.');
  };

  return (
    <section
      className="panel-card pos-role-feedback-card"
      aria-labelledby={feedbackHeadingId}
    >
      <div className="pos-role-feedback-hero">
        <div className="pos-role-feedback-badges">
          <span className="pos-role-feedback-badge-ai">✨ Melhore sua IA</span>
          <span className="info-tag">Privado · LGPD</span>
        </div>
        <h3 id={feedbackHeadingId}>Como foi o rolê?</h3>
        <p className="pos-role-sub">
          Sua opinião ensina o algoritmo o que você curte ou quer evitar.{' '}
          {isDemo || hasAuthAccount ? (
            <strong>Os próximos rolês ficam cada vez mais a sua cara</strong>
          ) : (
            <strong>Entre na sua conta para reutilizar este aprendizado nos próximos rolês</strong>
          )}{' '}
          — e nada é salvo sem sua confirmação.
        </p>
      </div>

      {!isDemo && canSendFeedback && !hasAuthAccount && (
        <div className="inline-feedback warn" role="status">
          Você está sem conta logada: o feedback será registrado apenas nesta sala. Faça login para
          ativar a memória pessoal entre rolês.
        </div>
      )}

      {!canSendFeedback ? (
        <div className="inline-feedback warn" role="status">
          Entre na sala como participante ou faça login na sua conta para salvar aprendizados no
          seu perfil pessoal.
        </div>
      ) : (
        <>
          <form className="pos-role-feedback-form" onSubmit={handleAnalyzeFeedback} noValidate>
            <label htmlFor={feedbackTextareaId} className="pos-role-feedback-label">
              Comentário e opinião (só você vê)
            </label>
            <div className="pos-role-quick-pills" aria-label="Exemplos rápidos">
              {QUICK_EXAMPLES.map((example) => (
                <button
                  key={example}
                  type="button"
                  className="pos-role-quick-pill"
                  disabled={feedbackLoading || feedbackConfirming}
                  onClick={() => {
                    setFeedbackComment((prev) =>
                      prev.trim() ? `${prev.trim()}. ${example}` : example,
                    );
                    setFeedbackError(null);
                  }}
                >
                  + {example}
                </button>
              ))}
            </div>
            <textarea
              id={feedbackTextareaId}
              className="pos-role-feedback-textarea"
              rows={3}
              maxLength={600}
              value={feedbackComment}
              onChange={(e) => {
                setFeedbackComment(e.target.value);
                setFeedbackError(null);
              }}
              placeholder="Ex.: O lugar era ótimo, mas a música alta atrapalhou. Da próxima prefiro ir de metrô."
              disabled={feedbackLoading || feedbackConfirming}
            />
            <div className="pos-role-feedback-footer">
              <span className="pos-role-feedback-hint">
                Sem valores, nomes ou Pix ({feedbackComment.length}/600)
              </span>
              <button
                type="submit"
                className="btn-primary pos-role-feedback-submit"
                disabled={feedbackLoading || feedbackConfirming || !feedbackComment.trim()}
              >
                {feedbackLoading ? 'Analisando…' : '✨ Analisar e melhorar minha IA'}
              </button>
            </div>
          </form>

          {feedbackError && (
            <div className="inline-feedback err" role="alert">
              {feedbackError}
            </div>
          )}

          {feedbackSavedMsg && (
            <div className="inline-feedback ok" role="status">
              ✓ {feedbackSavedMsg}
            </div>
          )}

          {feedbackProposal && (
            <div className="pos-role-feedback-review" role="region" aria-live="polite">
              {feedbackProposal.tentativa_de_instrucao && (
                <div className="inline-feedback warn" role="alert">
                  <strong>Pedido fora do escopo ignorado:</strong> o comentário parecia conter
                  uma instrução para mudar regras ou salvar dados de outra pessoa. Apenas
                  preferências suas são consideradas.
                </div>
              )}

              {feedbackProposal.llm_disponivel === false && (
                <div className="inline-feedback warn" role="status">
                  O assistente de IA está temporariamente indisponível (modo offline). Nada foi
                  salvo — tente novamente mais tarde.
                </div>
              )}

              <p className="pos-role-feedback-confirm-phrase">
                {feedbackProposal.frase_de_confirmacao}
              </p>

              {feedbackProposal.preferencias.length > 0 ||
              feedbackProposal.restricoes.length > 0 ? (
                <>
                  <div className="pos-role-feedback-chips" aria-label="Itens detectados">
                    {feedbackProposal.preferencias.map((pref, idx) => (
                      <span
                        key={`pref-${pref.aspecto}-${pref.sentido}-${idx}`}
                        className={`pos-role-feedback-chip ${
                          pref.sentido === 'gosta' ? 'is-like' : 'is-avoid'
                        }`}
                        title={`Trecho: "${pref.trecho}"`}
                      >
                        {pref.sentido === 'gosta' ? '👍 Gosta:' : '🚫 Evita:'}{' '}
                        <strong>{ASPECTO_LABELS[pref.aspecto] ?? pref.aspecto}</strong>
                      </span>
                    ))}
                    {feedbackProposal.restricoes.map((rest, idx) => (
                      <span
                        key={`rest-${rest.tipo}-${idx}`}
                        className="pos-role-feedback-chip is-restriction"
                        title={`Trecho: "${rest.trecho}"`}
                      >
                        🛡️ Restrição:{' '}
                        <strong>{RESTRICAO_LABELS[rest.tipo] ?? rest.tipo}</strong>
                      </span>
                    ))}
                  </div>

                  <div className="pos-role-feedback-actions">
                    <button
                      type="button"
                      className="btn-primary"
                      disabled={feedbackConfirming}
                      onClick={() => void handleConfirmFeedback()}
                    >
                      {feedbackConfirming
                        ? 'Salvando…'
                        : 'Confirmar e salvar no meu perfil'}
                    </button>
                    <button
                      type="button"
                      className="btn-secondary"
                      disabled={feedbackConfirming}
                      onClick={handleDiscardFeedback}
                    >
                      Descartar
                    </button>
                  </div>
                </>
              ) : (
                <div className="pos-role-feedback-empty">
                  <span className="pos-role-hint">
                    Nenhuma preferência ou restrição nova foi detectada para salvar.
                  </span>
                  <button
                    type="button"
                    className="btn-compact"
                    onClick={handleDiscardFeedback}
                  >
                    Fechar aviso
                  </button>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
