import { type FormEvent, useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  ApiError,
  buildWhatsappUrl,
  confirmarFeedbackPosRole,
  darBaixaRateio,
  formatBrl,
  getAuthToken,
  lancarDespesa,
  listarDespesas,
  proporFeedbackPosRole,
  type ItemDespesaPayload,
} from '../api/salasApi';
import type {
  AspectoPosRole,
  AtualizacaoLogPosRole,
  DespesaPosRole,
  ListaDespesasResposta,
  ParticipanteResumo,
  RestricaoPosRole,
  TipoChavePix,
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

const DEMO_PARTICIPANTS: ParticipanteResumo[] = [
  { id: 'joao', nome: 'João', preencheu: true },
  { id: 'pedro', nome: 'Pedro', preencheu: true },
  { id: 'bia', nome: 'Bia', preencheu: true },
  { id: 'marina', nome: 'Marina (Você)', preencheu: true },
];

const DEMO_AVISO_PIX =
  'Confira o nome do recebedor e o valor no aplicativo do seu banco antes de confirmar o pagamento.';

const DEMO_PIX_CODE =
  '00020126360014br.gov.bcb.pix0114joao@email.com520400005303986540570.005802BR5904JOAO6008BRASILIA62130509POSROLE016304A1B2';

const INITIAL_DEMO_DESPESAS: DespesaPosRole[] = [
  {
    id: 'demo-despesa-1',
    descricao: 'Conta do Beirute Bar',
    pagador_participante_id: 'joao',
    pagador_nome: 'João',
    valor_total_rs: '260.00',
    centavos_do_pagador_rs: '0.00',
    tipo_chave_pix: 'email',
    chave_pix_mascarada: 'jo***@email.com',
    participantes_presentes: ['joao', 'pedro', 'bia', 'marina'],
    itens: [{ descricao: 'Chope artesanal (3 pessoas)', valor_rs: '60.00', excluidos: ['bia'] }],
    quitado: false,
    criado_em: '2026-12-08T23:30:00-03:00',
    papel_na_despesa: 'devedor',
    total_pago_rs: '50.00',
    total_pendente_rs: '140.00',
    rateios: [
      {
        devedor_participante_id: 'pedro',
        devedor_nome: 'Pedro',
        valor_rs: '70.00',
        pago: false,
        pago_em: null,
      },
      {
        devedor_participante_id: 'bia',
        devedor_nome: 'Bia',
        valor_rs: '50.00',
        pago: true,
        pago_em: '2026-12-08T23:45:00-03:00',
      },
      {
        devedor_participante_id: 'marina',
        devedor_nome: 'Marina (Você)',
        valor_rs: '70.00',
        pago: false,
        pago_em: null,
      },
    ],
    meu_rateio: {
      devedor_participante_id: 'marina',
      devedor_nome: 'Marina (Você)',
      valor_rs: '70.00',
      pago: false,
      pago_em: null,
      codigo_pix: DEMO_PIX_CODE,
      pix_campos: {
        recebedor: 'JOAO',
        cidade: 'BRASILIA',
        valor_rs: '70.00',
        tipo_chave_pix: 'email',
      },
      aviso_conferencia: DEMO_AVISO_PIX,
    },
  },
];

interface DraftItem {
  key: string;
  descricao: string;
  valor: string;
  consumidores: string[];
}

function parseMoneyInput(raw: string): number | null {
  const cleaned = raw.trim().replace(/^R\$\s*/i, '').replace(/\s+/g, '');
  if (!cleaned) return null;
  let normalized = cleaned;
  if (cleaned.includes(',') && cleaned.includes('.')) {
    normalized = cleaned.replace(/\./g, '').replace(',', '.');
  } else if (cleaned.includes(',')) {
    normalized = cleaned.replace(',', '.');
  }
  const num = Number(normalized);
  if (!Number.isFinite(num) || num <= 0) return null;
  return Math.round(num * 100) / 100;
}

async function copyTextSafe(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fallback below
  }
  try {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', '');
    textarea.style.position = 'fixed';
    textarea.style.opacity = '0';
    document.body.appendChild(textarea);
    textarea.select();
    const ok = document.execCommand('copy');
    textarea.remove();
    return ok;
  } catch {
    return false;
  }
}

interface PosRoleSectionProps {
  roomCode: string;
  isDemo: boolean;
  participants: ParticipanteResumo[];
  myParticipantId?: string;
  participantToken?: string;
  organizerToken?: string;
  onToast: (message: string) => void;
}

export function PosRoleSection({
  roomCode,
  isDemo,
  participants,
  myParticipantId,
  participantToken,
  organizerToken,
  onToast,
}: PosRoleSectionProps) {
  const sectionHeadingId = useId();
  const formHeadingId = useId();
  const formContainerId = useId();
  const errorSummaryRef = useRef<HTMLDivElement | null>(null);

  const effectiveParticipants = isDemo ? DEMO_PARTICIPANTS : participants;

  const canUseParticipant = Boolean(participantToken);
  const canUseOrganizer = Boolean(organizerToken);
  const [actorMode, setActorMode] = useState<'participante' | 'organizador'>(() =>
    participantToken ? 'participante' : 'organizador',
  );

  useEffect(() => {
    if (actorMode === 'participante' && !canUseParticipant && canUseOrganizer) {
      setActorMode('organizador');
    } else if (actorMode === 'organizador' && !canUseOrganizer && canUseParticipant) {
      setActorMode('participante');
    }
  }, [actorMode, canUseParticipant, canUseOrganizer]);

  const activeToken =
    actorMode === 'participante'
      ? (participantToken ?? organizerToken ?? null)
      : (organizerToken ?? participantToken ?? null);

  const activeRole: 'participante' | 'organizador' =
    actorMode === 'organizador' && canUseOrganizer ? 'organizador' : 'participante';

  const [demoDespesas, setDemoDespesas] = useState<DespesaPosRole[]>(INITIAL_DEMO_DESPESAS);
  const [demoViewMode, setDemoViewMode] = useState<'devedor' | 'pagador'>('devedor');
  const [lista, setLista] = useState<ListaDespesasResposta | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [showForm, setShowForm] = useState(false);
  const [descricao, setDescricao] = useState('');
  const [valorTotal, setValorTotal] = useState('');
  const [chavePix, setChavePix] = useState('');
  const [tipoChavePix, setTipoChavePix] = useState<TipoChavePix | ''>('');
  const [pagadorId, setPagadorId] = useState<string>('');
  const [presentes, setPresentes] = useState<string[]>([]);
  const [draftItems, setDraftItems] = useState<DraftItem[]>([]);
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [payingKey, setPayingKey] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  // Estado do card "Como foi o rolê? — Aprendizado pessoal" (Issue #183)
  const feedbackHeadingId = useId();
  const feedbackTextareaId = useId();
  const [feedbackComment, setFeedbackComment] = useState('');
  const [feedbackLoading, setFeedbackLoading] = useState(false);
  const [feedbackConfirming, setFeedbackConfirming] = useState(false);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);
  const [feedbackProposal, setFeedbackProposal] = useState<AtualizacaoLogPosRole | null>(null);
  const [feedbackSavedMsg, setFeedbackSavedMsg] = useState<string | null>(null);

  const canSendFeedback = isDemo || Boolean(activeToken) || Boolean(getAuthToken());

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
        const simulated = simularFeedbackDemo(cleaned);
        setFeedbackProposal(simulated);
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

  const participantIdsKey = useMemo(
    () => effectiveParticipants.map((p) => p.id).join('|'),
    [effectiveParticipants],
  );

  useEffect(() => {
    const allIds = effectiveParticipants.map((p) => p.id);
    setPresentes((prev) => {
      const kept = prev.filter((id) => allIds.includes(id));
      return kept.length > 0 ? kept : allIds;
    });
    setPagadorId((prev) => {
      if (prev && allIds.includes(prev)) return prev;
      if (myParticipantId && allIds.includes(myParticipantId)) return myParticipantId;
      return allIds[0] ?? '';
    });
  }, [participantIdsKey, effectiveParticipants, myParticipantId]);

  const fetchDespesas = useCallback(async () => {
    if (isDemo || !activeToken) {
      setLista(null);
      setLoadError(null);
      return;
    }
    setLoading(true);
    setLoadError(null);
    try {
      const data = await listarDespesas(roomCode, activeToken);
      setLista(data);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Não foi possível carregar as despesas.';
      setLoadError(msg);
    } finally {
      setLoading(false);
    }
  }, [isDemo, activeToken, roomCode]);

  useEffect(() => {
    void fetchDespesas();
  }, [fetchDespesas]);

  const displayedDespesas: DespesaPosRole[] = useMemo(() => {
    if (!isDemo) return lista?.despesas ?? [];
    return demoDespesas.map((d) => ({
      ...d,
      papel_na_despesa: demoViewMode,
    }));
  }, [isDemo, lista, demoDespesas, demoViewMode]);

  const itemsSum = useMemo(() => {
    return draftItems.reduce((acc, item) => acc + (parseMoneyInput(item.valor) ?? 0), 0);
  }, [draftItems]);

  const parsedTotal = parseMoneyInput(valorTotal);
  const sharedRemainder = parsedTotal !== null ? Math.round((parsedTotal - itemsSum) * 100) / 100 : null;

  const togglePresente = (pid: string) => {
    setFormError(null);
    setPresentes((prev) => {
      const next = prev.includes(pid) ? prev.filter((id) => id !== pid) : [...prev, pid];
      setDraftItems((items) =>
        items.map((it) => ({
          ...it,
          consumidores: it.consumidores.filter((cid) => next.includes(cid)),
        })),
      );
      return next;
    });
  };

  const addDraftItem = () => {
    setFormError(null);
    setDraftItems((prev) => [
      ...prev,
      {
        key: `item-${Date.now()}-${prev.length}`,
        descricao: '',
        valor: '',
        consumidores: [...presentes],
      },
    ]);
  };

  const updateDraftItem = (key: string, patch: Partial<Omit<DraftItem, 'key'>>) => {
    setFormError(null);
    setDraftItems((prev) => prev.map((it) => (it.key === key ? { ...it, ...patch } : it)));
  };

  const toggleItemConsumer = (itemKey: string, pid: string) => {
    setFormError(null);
    setDraftItems((prev) =>
      prev.map((it) => {
        if (it.key !== itemKey) return it;
        const exists = it.consumidores.includes(pid);
        return {
          ...it,
          consumidores: exists
            ? it.consumidores.filter((id) => id !== pid)
            : [...it.consumidores, pid],
        };
      }),
    );
  };

  const removeDraftItem = (key: string) => {
    setFormError(null);
    setDraftItems((prev) => prev.filter((it) => it.key !== key));
  };

  const resetForm = () => {
    setDescricao('');
    setValorTotal('');
    setChavePix('');
    setTipoChavePix('');
    setDraftItems([]);
    setFormError(null);
    setPresentes(effectiveParticipants.map((p) => p.id));
  };

  const reportFormError = (msg: string) => {
    setFormError(msg);
    requestAnimationFrame(() => errorSummaryRef.current?.focus());
  };

  const handleCreateExpense = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setFormError(null);

    const totalNum = parseMoneyInput(valorTotal);
    if (totalNum === null) {
      reportFormError('Informe um valor total válido maior que zero (ex.: 180,00).');
      return;
    }
    const pixTrimmed = chavePix.trim();
    if (!pixTrimmed) {
      reportFormError('Informe a chave Pix de quem pagou a conta.');
      return;
    }
    if (presentes.length === 0) {
      reportFormError('Selecione pelo menos 1 participante presente na conta.');
      return;
    }

    const itensPayload: ItemDespesaPayload[] = [];
    let somaItens = 0;
    for (let idx = 0; idx < draftItems.length; idx += 1) {
      const it = draftItems[idx];
      const v = parseMoneyInput(it.valor);
      if (v === null) {
        reportFormError(`Informe um valor válido para o item #${idx + 1}.`);
        return;
      }
      if (it.consumidores.length === 0) {
        reportFormError(`Selecione quem consumiu o item #${idx + 1}.`);
        return;
      }
      somaItens += v;
      itensPayload.push({
        descricao: it.descricao.trim() || `Item ${idx + 1}`,
        valor: v.toFixed(2),
        consumidores: it.consumidores,
      });
    }

    if (somaItens > totalNum + 0.001) {
      reportFormError(
        `A soma dos itens (${formatBrl(somaItens)}) ultrapassa o valor total (${formatBrl(totalNum)}).`,
      );
      return;
    }

    if (isDemo) {
      const payer =
        effectiveParticipants.find((p) => p.id === (pagadorId || 'marina')) ??
        effectiveParticipants[0];
      const basePart = Math.max(0, totalNum - somaItens) / presentes.length;
      const devidos = presentes
        .filter((pid) => pid !== payer.id)
        .map((pid) => {
          const extra = itensPayload.reduce((acc, it) => {
            const c = it.consumidores ?? [];
            return c.includes(pid) ? acc + Number(it.valor) / c.length : acc;
          }, 0);
          const val = Math.round((basePart + extra) * 100) / 100;
          const person = effectiveParticipants.find((p) => p.id === pid);
          return {
            devedor_participante_id: pid,
            devedor_nome: person?.nome ?? pid,
            valor_rs: val.toFixed(2),
            pago: false,
            pago_em: null,
          };
        });
      const totalPendente = devidos.reduce((acc, r) => acc + Number(r.valor_rs), 0);
      const novaDemo: DespesaPosRole = {
        id: `demo-despesa-${Date.now()}`,
        descricao: descricao.trim() || 'Nova despesa do rolê',
        pagador_participante_id: payer.id,
        pagador_nome: payer.nome,
        valor_total_rs: totalNum.toFixed(2),
        centavos_do_pagador_rs: '0.00',
        tipo_chave_pix: tipoChavePix || 'email',
        chave_pix_mascarada: pixTrimmed.length > 6 ? `${pixTrimmed.slice(0, 3)}***${pixTrimmed.slice(-3)}` : '***',
        participantes_presentes: presentes,
        itens: itensPayload.map((it) => ({
          descricao: it.descricao,
          valor_rs: String(it.valor),
          excluidos: presentes.filter((pid) => !(it.consumidores ?? []).includes(pid)),
        })),
        quitado: devidos.length === 0,
        criado_em: new Date().toISOString(),
        papel_na_despesa: 'pagador',
        total_pago_rs: '0.00',
        total_pendente_rs: totalPendente.toFixed(2),
        rateios: devidos,
        meu_rateio:
          devidos.length > 0
            ? {
                ...devidos[0],
                codigo_pix: DEMO_PIX_CODE,
                pix_campos: {
                  recebedor: payer.nome.toUpperCase(),
                  cidade: 'BRASILIA',
                  valor_rs: devidos[0].valor_rs,
                  tipo_chave_pix: tipoChavePix || 'email',
                },
                aviso_conferencia: DEMO_AVISO_PIX,
              }
            : null,
      };
      setDemoDespesas((prev) => [novaDemo, ...prev]);
      setDemoViewMode('pagador');
      resetForm();
      setShowForm(false);
      onToast('Despesa de demonstração calculada!');
      return;
    }

    if (!activeToken) {
      reportFormError('Você precisa estar autenticado na sala para lançar uma despesa.');
      return;
    }

    if (activeRole === 'organizador' && !pagadorId) {
      reportFormError('Selecione quem pagou a conta.');
      return;
    }

    setSubmitting(true);
    try {
      await lancarDespesa(roomCode, activeToken, {
        valor_total_rs: totalNum.toFixed(2),
        chave_pix: pixTrimmed,
        tipo_chave_pix: tipoChavePix || null,
        pagador_participante_id: activeRole === 'organizador' ? pagadorId : undefined,
        participantes_presentes: presentes,
        itens: itensPayload,
        descricao: descricao.trim(),
      });
      await fetchDespesas();
      resetForm();
      setShowForm(false);
      onToast('Conta dividida! Códigos Pix prontos para a turma.');
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Não foi possível salvar a despesa.';
      reportFormError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleCopyPix = async (despesaId: string, codigoPix: string, valorRs: string) => {
    const ok = await copyTextSafe(codigoPix);
    if (ok) {
      setCopiedId(despesaId);
      window.setTimeout(() => {
        setCopiedId((curr) => (curr === despesaId ? null : curr));
      }, 2500);
      onToast(`Pix copia e cola (${formatBrl(valorRs)}) copiado!`);
    } else {
      onToast('Não foi possível copiar automaticamente. Selecione o código abaixo.');
    }
  };

  const handleMarkPaid = async (despesaId: string, devedorId: string, devedorNome: string) => {
    const key = `${despesaId}:${devedorId}`;
    if (isDemo) {
      setDemoDespesas((prev) =>
        prev.map((d) => {
          if (d.id !== despesaId || !d.rateios) return d;
          const nextRateios = d.rateios.map((r) =>
            r.devedor_participante_id === devedorId
              ? { ...r, pago: true, pago_em: new Date().toISOString() }
              : r,
          );
          const totalPago = nextRateios
            .filter((r) => r.pago)
            .reduce((acc, r) => acc + Number(r.valor_rs), 0);
          const totalPendente = nextRateios
            .filter((r) => !r.pago)
            .reduce((acc, r) => acc + Number(r.valor_rs), 0);
          const nextMeu =
            d.meu_rateio && d.meu_rateio.devedor_participante_id === devedorId
              ? { ...d.meu_rateio, pago: true, pago_em: new Date().toISOString() }
              : d.meu_rateio;
          return {
            ...d,
            rateios: nextRateios,
            meu_rateio: nextMeu,
            total_pago_rs: totalPago.toFixed(2),
            total_pendente_rs: totalPendente.toFixed(2),
            quitado: nextRateios.every((r) => r.pago),
          };
        }),
      );
      onToast(`Pagamento de ${devedorNome} confirmado!`);
      return;
    }

    if (!activeToken) return;
    setPayingKey(key);
    try {
      await darBaixaRateio(roomCode, despesaId, devedorId, activeToken);
      await fetchDespesas();
      onToast(`Pagamento de ${devedorNome} marcado como pago!`);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Erro ao confirmar pagamento.';
      onToast(msg);
    } finally {
      setPayingKey(null);
    }
  };

  return (
    <section className="panel-card pos-role-card" aria-labelledby={sectionHeadingId}>
      <div className="pos-role-head">
        <div>
          <div className="pos-role-title-row">
            <h3 id={sectionHeadingId}>Pós-Rolê · Divisão da conta &amp; Pix</h3>
            <span className="info-tag ok">Centavos exatos</span>
          </div>
          <p className="card-sub">
            Divida a conta com itens compartilhados parcialmente e gere o Pix copia e cola individual.
          </p>
        </div>

        <div className="pos-role-head-actions">
          {isDemo && (
            <div className="pos-role-mode-switch" role="group" aria-label="Simular visão na sala DEMO">
              <button
                type="button"
                className={`btn-compact ${demoViewMode === 'devedor' ? 'switcher-active' : ''}`}
                aria-pressed={demoViewMode === 'devedor'}
                onClick={() => setDemoViewMode('devedor')}
              >
                Visão devedor
              </button>
              <button
                type="button"
                className={`btn-compact ${demoViewMode === 'pagador' ? 'switcher-active' : ''}`}
                aria-pressed={demoViewMode === 'pagador'}
                onClick={() => setDemoViewMode('pagador')}
              >
                Visão pagador
              </button>
            </div>
          )}

          {!isDemo && canUseParticipant && canUseOrganizer && (
            <div className="pos-role-mode-switch" role="group" aria-label="Alternar papel no Pós-Rolê">
              <button
                type="button"
                className={`btn-compact ${actorMode === 'participante' ? 'switcher-active' : ''}`}
                aria-pressed={actorMode === 'participante'}
                onClick={() => setActorMode('participante')}
              >
                Meu perfil
              </button>
              <button
                type="button"
                className={`btn-compact ${actorMode === 'organizador' ? 'switcher-active' : ''}`}
                aria-pressed={actorMode === 'organizador'}
                onClick={() => setActorMode('organizador')}
              >
                Organizador
              </button>
            </div>
          )}

          {(isDemo || activeToken) && (
            <button
              type="button"
              className="btn-primary"
              aria-expanded={showForm}
              aria-controls={formContainerId}
              onClick={() => {
                setShowForm((prev) => !prev);
                setFormError(null);
              }}
            >
              {showForm ? 'Fechar formulário' : '+ Dividir nova conta'}
            </button>
          )}
        </div>
      </div>

      {!isDemo && !activeToken && (
        <div className="empty-state-box">
          <strong>Entre na sala para usar o Pós-Rolê</strong>
          <p>
            Por privacidade (LGPD), cada pessoa só vê o próprio valor a pagar e o próprio código Pix.
            Acesse com seu perfil de participante ou token de organizador.
          </p>
        </div>
      )}

      {!isDemo && activeToken && lista && (
        <div className="pos-role-summary-strip">
          <span className="info-tag">
            {lista.total_despesas} {lista.total_despesas === 1 ? 'despesa' : 'despesas'}
          </span>
          {Number(lista.total_a_pagar_rs) > 0 && (
            <span className="info-tag warn">Você deve: {formatBrl(lista.total_a_pagar_rs)}</span>
          )}
          {Number(lista.total_a_receber_rs) > 0 && (
            <span className="info-tag ok">A receber: {formatBrl(lista.total_a_receber_rs)}</span>
          )}
          {lista.total_pendente_sala_rs !== undefined && (
            <span className="info-tag">
              Pendente na sala: {formatBrl(lista.total_pendente_sala_rs)}
            </span>
          )}
          <button
            type="button"
            className="btn-compact"
            onClick={() => void fetchDespesas()}
            disabled={loading}
          >
            {loading ? 'Atualizando…' : 'Atualizar'}
          </button>
        </div>
      )}

      {showForm && (isDemo || activeToken) && (
        <div id={formContainerId} className="pos-role-form-wrap">
          <form
            className="pos-role-form"
            aria-labelledby={formHeadingId}
            onSubmit={(e) => void handleCreateExpense(e)}
            noValidate
          >
            <h4 id={formHeadingId} className="pos-role-form-title">
              Lançar despesa e calcular rateio
            </h4>

            {formError && (
              <div
                ref={errorSummaryRef}
                tabIndex={-1}
                role="alert"
                className="pos-role-alert"
              >
                {formError}
              </div>
            )}

            <div className="pos-role-grid-2">
              <div className="field-group">
                <label htmlFor="pos-role-desc">Descrição da conta</label>
                <input
                  id="pos-role-desc"
                  name="descricao"
                  type="text"
                  className="text-input"
                  maxLength={80}
                  placeholder="Ex.: Conta do Beirute Bar"
                  value={descricao}
                  onChange={(e) => {
                    setDescricao(e.target.value);
                    setFormError(null);
                  }}
                />
              </div>

              <div className="field-group">
                <label htmlFor="pos-role-total">
                  Valor total (R$) <span aria-hidden="true">*</span>
                </label>
                <input
                  id="pos-role-total"
                  name="valor_total_rs"
                  type="text"
                  inputMode="decimal"
                  required
                  className="text-input"
                  placeholder="Ex.: 240,00"
                  value={valorTotal}
                  onChange={(e) => {
                    setValorTotal(e.target.value);
                    setFormError(null);
                  }}
                />
              </div>
            </div>

            <div className="pos-role-grid-2">
              <div className="field-group">
                <label htmlFor="pos-role-pix">
                  Chave Pix de quem pagou <span aria-hidden="true">*</span>
                </label>
                <input
                  id="pos-role-pix"
                  name="chave_pix"
                  type="text"
                  required
                  autoCorrect="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  className="text-input"
                  placeholder="E-mail, celular (+55...), CPF ou chave aleatória"
                  value={chavePix}
                  onChange={(e) => {
                    setChavePix(e.target.value);
                    setFormError(null);
                  }}
                />
              </div>

              <div className="field-group">
                <label htmlFor="pos-role-tipo-pix">Tipo da chave Pix (opcional)</label>
                <select
                  id="pos-role-tipo-pix"
                  name="tipo_chave_pix"
                  className="text-input"
                  value={tipoChavePix}
                  onChange={(e) => setTipoChavePix(e.target.value as TipoChavePix | '')}
                >
                  <option value="">Detectar automaticamente</option>
                  <option value="email">E-mail</option>
                  <option value="telefone">Telefone</option>
                  <option value="cpf">CPF</option>
                  <option value="cnpj">CNPJ</option>
                  <option value="aleatoria">Chave aleatória (EVP)</option>
                </select>
              </div>
            </div>

            {(isDemo || activeRole === 'organizador') && (
              <div className="field-group">
                <label htmlFor="pos-role-pagador">
                  Quem pagou a conta? <span aria-hidden="true">*</span>
                </label>
                <select
                  id="pos-role-pagador"
                  name="pagador_participante_id"
                  className="text-input"
                  required
                  value={pagadorId}
                  onChange={(e) => setPagadorId(e.target.value)}
                >
                  {effectiveParticipants.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.nome}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <fieldset className="pos-role-fieldset">
              <legend>Quem participou da conta?</legend>
              <div className="pos-role-checks">
                {effectiveParticipants.map((p) => {
                  const checked = presentes.includes(p.id);
                  const checkId = `pos-presente-${p.id}`;
                  return (
                    <div key={p.id} className="pos-role-check-chip">
                      <input
                        id={checkId}
                        type="checkbox"
                        checked={checked}
                        onChange={() => togglePresente(p.id)}
                      />
                      <label htmlFor={checkId}>{p.nome}</label>
                    </div>
                  );
                })}
              </div>
            </fieldset>

            <div className="pos-role-items-block">
              <div className="pos-role-items-head">
                <div>
                  <strong>Itens compartilhados parcialmente (opcional)</strong>
                  <p className="pos-role-hint">
                    Use quando alguém não bebeu álcool ou pediu algo separado. O restante é dividido
                    igualmente entre os presentes.
                  </p>
                </div>
                <button type="button" className="btn-compact" onClick={addDraftItem}>
                  + Adicionar item parcial
                </button>
              </div>

              {draftItems.length > 0 && (
                <div className="pos-role-draft-list">
                  {draftItems.map((item, idx) => (
                    <div key={item.key} className="pos-role-draft-item">
                      <div className="pos-role-draft-top">
                        <div className="field-group">
                          <label htmlFor={`item-desc-${item.key}`}>Item #{idx + 1}</label>
                          <input
                            id={`item-desc-${item.key}`}
                            type="text"
                            className="text-input compact-input"
                            maxLength={80}
                            placeholder="Ex.: Chope ou sobremesa"
                            value={item.descricao}
                            onChange={(e) =>
                              updateDraftItem(item.key, { descricao: e.target.value })
                            }
                          />
                        </div>
                        <div className="field-group">
                          <label htmlFor={`item-val-${item.key}`}>Valor (R$)</label>
                          <input
                            id={`item-val-${item.key}`}
                            type="text"
                            inputMode="decimal"
                            className="text-input compact-input"
                            placeholder="60,00"
                            value={item.valor}
                            onChange={(e) => updateDraftItem(item.key, { valor: e.target.value })}
                          />
                        </div>
                        <button
                          type="button"
                          className="btn-compact pos-role-remove-btn"
                          aria-label={`Remover item ${idx + 1}`}
                          onClick={() => removeDraftItem(item.key)}
                        >
                          Remover
                        </button>
                      </div>

                      <fieldset className="pos-role-fieldset pos-role-fieldset--inner">
                        <legend>Quem consumiu este item?</legend>
                        <div className="pos-role-checks">
                          {effectiveParticipants
                            .filter((p) => presentes.includes(p.id))
                            .map((p) => {
                              const cid = `item-${item.key}-c-${p.id}`;
                              const checked = item.consumidores.includes(p.id);
                              return (
                                <div key={p.id} className="pos-role-check-chip">
                                  <input
                                    id={cid}
                                    type="checkbox"
                                    checked={checked}
                                    onChange={() => toggleItemConsumer(item.key, p.id)}
                                  />
                                  <label htmlFor={cid}>{p.nome}</label>
                                </div>
                              );
                            })}
                        </div>
                      </fieldset>
                    </div>
                  ))}

                  {sharedRemainder !== null && (
                    <p className="pos-role-hint">
                      Restante dividido igualmente entre {presentes.length} participante(s):{' '}
                      <strong>
                        {sharedRemainder >= 0 ? formatBrl(sharedRemainder) : 'Valor excedido'}
                      </strong>
                    </p>
                  )}
                </div>
              )}
            </div>

            <div className="btn-row">
              <button type="submit" className="btn-primary" disabled={submitting}>
                {submitting ? 'Calculando rateio…' : 'Calcular divisão e salvar'}
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  resetForm();
                  setShowForm(false);
                }}
              >
                Cancelar
              </button>
            </div>
          </form>
        </div>
      )}

      {loadError && (
        <div role="alert" className="pos-role-alert">
          {loadError}
        </div>
      )}

      {!isDemo && activeToken && loading && displayedDespesas.length === 0 && (
        <p className="card-sub">Carregando despesas da sala…</p>
      )}

      {(isDemo || activeToken) && !loading && displayedDespesas.length === 0 && !loadError && (
        <div className="empty-state-box">
          <strong>Nenhuma conta dividida ainda</strong>
          <p>
            Quando fecharem a conta no local, clique em &ldquo;+ Dividir nova conta&rdquo; para
            calcular o rateio exato e gerar o Pix copia e cola de cada pessoa.
          </p>
        </div>
      )}

      {displayedDespesas.length > 0 && (
        <ul className="pos-role-list" aria-label="Despesas do pós-rolê">
          {displayedDespesas.map((despesa) => {
            const isCopied = copiedId === despesa.id;
            return (
              <li key={despesa.id} className="pos-role-expense-card">
                <div className="pos-role-expense-head">
                  <div>
                    <strong className="pos-role-expense-title">
                      {despesa.descricao || 'Despesa do rolê'}
                    </strong>
                    <div className="pos-role-expense-meta">
                      <span>Pago por {despesa.pagador_nome}</span>
                      {despesa.valor_total_rs && (
                        <span> · Total {formatBrl(despesa.valor_total_rs)}</span>
                      )}
                      {despesa.chave_pix_mascarada && (
                        <span> · Pix {despesa.chave_pix_mascarada}</span>
                      )}
                    </div>
                  </div>
                  <span className={`info-tag ${despesa.quitado ? 'ok' : 'warn'}`}>
                    {despesa.quitado ? 'Quitada' : 'Em aberto'}
                  </span>
                </div>

                {despesa.papel_na_despesa === 'devedor' && despesa.meu_rateio && (
                  <div className="pos-role-pix-box">
                    <div className="pos-role-pix-top">
                      <div>
                        <span className="pos-role-pix-label">Sua parte nesta conta</span>
                        <strong className="pos-role-pix-value">
                          {formatBrl(despesa.meu_rateio.valor_rs)}
                        </strong>
                      </div>
                      <span className={`info-tag ${despesa.meu_rateio.pago ? 'ok' : 'warn'}`}>
                        {despesa.meu_rateio.pago ? 'Pago ✓' : 'A pagar'}
                      </span>
                    </div>

                    {despesa.meu_rateio.pago ? (
                      <div className="inline-feedback ok" role="status">
                        ✓ Tudo certo! Seu pagamento já foi confirmado por{' '}
                        <strong>{despesa.pagador_nome}</strong>.
                      </div>
                    ) : (
                      <>
                        <p className="pos-role-steps-hint">
                          <strong>Como finalizar:</strong> 1. Copie o Pix → 2. Pague no app do seu
                          banco → 3. Avise <strong>{despesa.pagador_nome}</strong> para dar baixa
                          aqui.
                        </p>

                        <div className="pos-role-pix-actions">
                          <button
                            type="button"
                            className="btn-primary"
                            onClick={() =>
                              void handleCopyPix(
                                despesa.id,
                                despesa.meu_rateio!.codigo_pix,
                                despesa.meu_rateio!.valor_rs,
                              )
                            }
                          >
                            {isCopied
                              ? 'Pix copiado! ✓'
                              : `Copiar Pix (${formatBrl(despesa.meu_rateio.valor_rs)})`}
                          </button>

                          <a
                            href={buildWhatsappUrl(
                              `Oi ${despesa.pagador_nome}! Acabei de fazer o Pix de ${formatBrl(
                                despesa.meu_rateio.valor_rs,
                              )} referente a "${despesa.descricao || 'Despesa do rolê'}" no Qual o Plano? Pode dar baixa lá!`,
                            )}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="btn-secondary"
                          >
                            💬 Avisar no WhatsApp que paguei
                          </a>
                        </div>

                        <p className="pos-role-pix-warning">
                          <strong>Atenção:</strong> {despesa.meu_rateio.aviso_conferencia}
                        </p>

                        <details className="pos-role-pix-details">
                          <summary>Ver código Pix copia e cola</summary>
                          <div className="pos-role-pix-meta">
                            Recebedor: <strong>{despesa.meu_rateio.pix_campos.recebedor}</strong> ·
                            Cidade: <strong>{despesa.meu_rateio.pix_campos.cidade}</strong>
                          </div>
                          <code className="pos-role-pix-code">{despesa.meu_rateio.codigo_pix}</code>
                        </details>
                      </>
                    )}
                  </div>
                )}

                {(despesa.papel_na_despesa === 'pagador' ||
                  despesa.papel_na_despesa === 'organizador') &&
                  despesa.rateios && (
                    <div className="pos-role-rateios-wrap">
                      {despesa.itens && despesa.itens.length > 0 && (
                        <div className="pos-role-items-summary">
                          {despesa.itens.map((it, i) => (
                            <span key={`${despesa.id}-it-${i}`} className="info-tag">
                              {it.descricao || `Item ${i + 1}`}: {formatBrl(it.valor_rs)}
                            </span>
                          ))}
                        </div>
                      )}

                      <div className="pos-role-totals-row">
                        <span>Recebido: {formatBrl(despesa.total_pago_rs)}</span>
                        <span>Pendente: {formatBrl(despesa.total_pendente_rs)}</span>
                        {Number(despesa.centavos_do_pagador_rs ?? 0) > 0 && (
                          <span>
                            Centavos absorvidos: {formatBrl(despesa.centavos_do_pagador_rs)}
                          </span>
                        )}
                      </div>

                      {despesa.rateios.length === 0 ? (
                        <p className="pos-role-hint">Nenhum valor pendente de outros participantes.</p>
                      ) : (
                        <ul className="pos-role-rateio-list">
                          {despesa.rateios.map((r) => {
                            const key = `${despesa.id}:${r.devedor_participante_id}`;
                            const isBusy = payingKey === key;
                            return (
                              <li key={r.devedor_participante_id} className="pos-role-rateio-row">
                                <div className="pos-role-rateio-info">
                                  <strong>{r.devedor_nome}</strong>
                                  <span>{formatBrl(r.valor_rs)}</span>
                                </div>
                                {r.pago ? (
                                  <span className="info-tag ok">Pago ✓</span>
                                ) : (
                                  <button
                                    type="button"
                                    className="btn-compact"
                                    disabled={isBusy}
                                    aria-label={`Marcar rateio de ${r.devedor_nome} como pago`}
                                    onClick={() =>
                                      void handleMarkPaid(
                                        despesa.id,
                                        r.devedor_participante_id,
                                        r.devedor_nome,
                                      )
                                    }
                                  >
                                    {isBusy ? 'Salvando…' : 'Marcar como pago'}
                                  </button>
                                )}
                              </li>
                            );
                          })}
                        </ul>
                      )}
                    </div>
                  )}

                {despesa.papel_na_despesa === 'isento' && (
                  <p className="pos-role-hint">Você não participou desta despesa (isento).</p>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {/* Card do Agente Pessoal Pós-Rolê (Issue #183 — opt-in LGPD) */}
      <div className="pos-role-feedback-card" aria-labelledby={feedbackHeadingId}>
        <div className="pos-role-feedback-head">
          <div>
            <h3 id={feedbackHeadingId}>Como foi o rolê? — Aprendizado pessoal</h3>
            <p className="pos-role-sub">
              Conte o que você curtiu ou evitaria da próxima vez. Seu Agente Pessoal propõe
              ajustes e <strong>só salva depois da sua confirmação</strong>.
            </p>
          </div>
          <span className="info-tag">Privado · LGPD</span>
        </div>

        {!canSendFeedback ? (
          <div className="inline-feedback warn" role="status">
            Entre na sala como participante ou faça login na sua conta para salvar aprendizados no
            seu perfil pessoal.
          </div>
        ) : (
          <>
            <form className="pos-role-feedback-form" onSubmit={handleAnalyzeFeedback} noValidate>
              <label htmlFor={feedbackTextareaId} className="pos-role-feedback-label">
                Seu comentário sobre o rolê (só você vê)
              </label>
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
                  Não guardamos valores em R$, nomes de amigos, endereços ou chaves Pix (
                  {feedbackComment.length}/600).
                </span>
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={feedbackLoading || feedbackConfirming || !feedbackComment.trim()}
                >
                  {feedbackLoading ? 'Analisando…' : 'Analisar comentário'}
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
      </div>
    </section>
  );
}
