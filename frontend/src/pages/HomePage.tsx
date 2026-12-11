import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ApiError, CODIGO_DEMO, buildInviteUrl, normalizeRoomCode } from '../api/salasApi';
import { BrasiliaMascote } from '../components/BrasiliaMascote';
import type { AppRoute, PainelSala, RoomModalTab, RoomStatus, SavedRoomMeta } from '../types/role';

interface HomePageProps {
  isAuthenticated: boolean;
  defaultOrganizer: string;
  createdRoomCode: string | null;
  savedRooms: SavedRoomMeta[];
  onCreateRoom: (
    name: string,
    organizer: string,
    maiorDeIdade: boolean,
    participantesEsperados?: number | null,
  ) => Promise<PainelSala>;
  onJoinCode: (code: string) => Promise<PainelSala>;
  onSelectRoom: (code: string, target: AppRoute) => void;
  onNavigate: (route: AppRoute) => void;
  onToast: (message: string) => void;
}

const STATUS_TO_UI: Record<
  RoomStatus,
  { badgeText: string; badgeTone: 'ok' | 'warn' | 'melon'; targetRoute: AppRoute }
> = {
  coletando: { badgeText: 'Preencher', badgeTone: 'melon', targetRoute: '/meus-dados' },
  votacao: { badgeText: 'Votar agora', badgeTone: 'warn', targetRoute: '/votacao' },
  orquestrado: { badgeText: 'Confirmado', badgeTone: 'ok', targetRoute: '/resultado' },
};

function getTimeGreeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return 'Bom dia';
  if (hour < 18) return 'Boa tarde';
  return 'Boa noite';
}

export function HomePage({
  isAuthenticated,
  defaultOrganizer,
  createdRoomCode,
  savedRooms,
  onCreateRoom,
  onJoinCode,
  onSelectRoom,
  onNavigate,
  onToast,
}: HomePageProps) {
  const [modalOpen, setModalOpen] = useState(false);
  const [modalTab, setModalTab] = useState<RoomModalTab>('create');
  const [newRoomName, setNewRoomName] = useState('');
  const [expectedCount, setExpectedCount] = useState('');
  const [organizerName, setOrganizerName] = useState(defaultOrganizer);
  const [isAdult, setIsAdult] = useState(true);
  const [joinCode, setJoinCode] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    setOrganizerName(defaultOrganizer);
  }, [defaultOrganizer]);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (modalOpen && !dlg.open) dlg.showModal();
    else if (!modalOpen && dlg.open) dlg.close();
  }, [modalOpen]);

  const openRoomPopup = (tab: RoomModalTab) => {
    setModalTab(tab);
    setModalError(null);
    setModalOpen(true);
  };

  const handleCreateSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const cleanedRoom = newRoomName.trim();
    const cleanedOrg = organizerName.trim();
    setModalError(null);

    if (!cleanedRoom || !cleanedOrg) {
      setModalError('Preencha o nome do rolê e o seu nome.');
      return;
    }
    if (!isAdult) {
      setModalError('O Orquestrador de Rolês é exclusivo para maiores de 18 anos.');
      return;
    }
    const expectedTrimmed = expectedCount.trim();
    const expectedParsed = expectedTrimmed === '' ? null : Number(expectedTrimmed);
    if (
      expectedParsed !== null &&
      (!Number.isInteger(expectedParsed) || expectedParsed < 2 || expectedParsed > 20)
    ) {
      setModalError('Quantas pessoas vão participar? Use um número de 2 a 20 (ou deixe vazio se ainda não souber).');
      return;
    }

    setSubmitting(true);
    try {
      const sala = await onCreateRoom(cleanedRoom, cleanedOrg, true, expectedParsed);
      setNewRoomName('');
      setModalOpen(false);
      onToast(`Sala "${sala.nome_role}" criada! Código ${sala.codigo}`);
      onNavigate('/meus-dados');
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Não foi possível criar a sala agora.';
      setModalError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleJoinSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const code = normalizeRoomCode(joinCode);
    setModalError(null);

    if (!code || !/^[A-Z0-9-]{4,12}$/.test(code)) {
      setModalError('Digite o código da sala (ex: ROLE-7KQ2 ou as 4 letras finais).');
      return;
    }

    if (code === CODIGO_DEMO) {
      setModalOpen(false);
      onSelectRoom(CODIGO_DEMO, '/votacao');
      return;
    }

    setSubmitting(true);
    try {
      const sala = await onJoinCode(code);
      setModalOpen(false);
      const target = STATUS_TO_UI[sala.status].targetRoute;
      onToast(`Entrando em "${sala.nome_role}" (${sala.codigo})...`);
      onNavigate(target);
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : `Não encontrei a sala ${code}. Confira o código com quem convidou.`;
      setModalError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  const copyRoomLink = () => {
    if (!createdRoomCode) return;
    const url = buildInviteUrl(createdRoomCode);
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(url).catch(() => {});
    }
    onToast(`Link copiado: ${url}`);
  };

  const activeRooms = savedRooms.filter((r) => r.status !== 'orquestrado');
  const concludedRooms = savedRooms.filter((r) => r.status === 'orquestrado');
  const hasConcluded = concludedRooms.length > 0;
  const firstName = defaultOrganizer.trim().split(' ')[0];

  return (
    <main id="conteudo-principal" className="home-workspace">
      <section className="home-hero-bento" aria-label="Boas-vindas e ações rápidas">
        <div className="home-hero-glow" aria-hidden="true" />
        <svg
          className="home-hero-cathedral"
          viewBox="0 0 220 120"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M35 112C68 84 85 45 92 10M185 112C152 84 135 45 128 10M60 112C82 82 95 48 100 10M160 112C138 82 125 48 120 10M85 112C96 84 104 48 107 10M135 112C124 84 116 48 113 10"
            stroke="currentColor"
            strokeWidth="2.4"
            strokeLinecap="round"
          />
          <line x1="20" y1="112" x2="200" y2="112" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
        </svg>

        <div className="home-hero-content">
          <div className="home-hero-pills">
            <span className="hero-stat-pill">📍 Brasília · 289 lugares</span>
            <span className="hero-stat-pill">
              {activeRooms.length === 1 ? '1 sala ativa' : `${activeRooms.length} salas ativas`}
            </span>
            {hasConcluded && (
              <span className="hero-stat-pill">
                {concludedRooms.length === 1
                  ? '1 rolê fechado'
                  : `${concludedRooms.length} rolês fechados`}
              </span>
            )}
            {!isAuthenticated && (
              <span className="hero-stat-pill hero-stat-pill--accent">
                Convidados entram sem conta
              </span>
            )}
          </div>

          <h1>
            {firstName
              ? `${getTimeGreeting()}, ${firstName}. Qual o plano de hoje?`
              : `${getTimeGreeting()}! Qual o plano de hoje?`}
          </h1>
          <p className="home-hero-sub">
            Crie uma sala em segundos, mande o código no WhatsApp e deixe a IA equilibrar orçamento
            e trajeto no DF em segredo.
          </p>
        </div>

        <div className="home-hero-actions">
          <button
            type="button"
            className="btn-hero-primary"
            onClick={() => openRoomPopup('create')}
          >
            + Criar nova sala
          </button>
          <button
            type="button"
            className="btn-hero-glass"
            onClick={() => openRoomPopup('join')}
          >
            Entrar com código
          </button>
        </div>
      </section>

      {createdRoomCode && (
        <div className="code-box code-box--banner">
          <div>
            <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--muted)' }}>
              Última sala criada — compartilhe no grupo:
            </div>
            <code>{createdRoomCode}</code>
          </div>
          <div className="btn-row">
            <button type="button" className="btn-secondary" onClick={copyRoomLink}>
              Copiar link
            </button>
            <button
              type="button"
              className="btn-primary"
              onClick={() => onSelectRoom(createdRoomCode, '/meus-dados')}
            >
              Preencher meus dados →
            </button>
          </div>
        </div>
      )}

      <div className={`home-bento-grid ${hasConcluded ? 'home-bento-grid--two' : ''}`}>
        {/* Meus grupos ativos em destaque */}
        <div className="home-col-stack">
          <section className="panel-card stretch groups-hero-card">
            <div className="groups-hero-head">
              <div>
                <h2>Meus grupos ativos</h2>
                <p className="card-sub">
                  Entre em uma sala para preencher seus dados secretos ou votar nos lugares.
                </p>
              </div>
              <span className="info-tag">
                {activeRooms.length === 1 ? '1 sala ativa' : `${activeRooms.length} salas ativas`}
              </span>
            </div>

            {activeRooms.length === 0 ? (
              <div className="empty-state-box">
                <BrasiliaMascote
                  mood="idle"
                  variant="inline"
                  size="sm"
                  badge="Pronta pro rolê"
                  caption="Crie uma sala ou cole o código de um convite para ligar o motor!"
                />
                <strong>Você ainda não está em nenhuma sala ativa</strong>
                <p>
                  Crie uma sala para sua turma ou cole o código de um convite para combinar o
                  próximo encontro no DF.
                </p>
                <div className="btn-row" style={{ marginTop: '6px' }}>
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={() => openRoomPopup('create')}
                  >
                    + Criar minha primeira sala
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => openRoomPopup('join')}
                  >
                    Tenho um código
                  </button>
                </div>
              </div>
            ) : (
              <div className="groups-list">
                {activeRooms.map((room) => {
                  const ui = STATUS_TO_UI[room.status] ?? STATUS_TO_UI.coletando;
                  return (
                    <button
                      key={room.codigo}
                      type="button"
                      className={`group-item group-tone-${ui.badgeTone}`}
                      onClick={() => onSelectRoom(room.codigo, ui.targetRoute)}
                    >
                      <div className="group-main">
                        <strong>{room.nomeRole}</strong>
                        <span>
                          Sala {room.codigo}
                          {room.preencheram ? ` · ${room.preencheram} confirmaram` : ''}
                        </span>
                      </div>
                      <span className={`info-tag ${ui.badgeTone}`}>{ui.badgeText}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </section>
        </div>

        {/* Direita: Histórico de rolês só ocupa coluna inteira quando há rolês fechados */}
        {hasConcluded && (
          <div className="home-col-stack">
            <section className="panel-card stretch">
              <div className="card-header">
                <h2>Histórico de rolês</h2>
                <span className="info-tag ok">Concluídos</span>
              </div>
              <p className="card-sub">Últimos encontros fechados pelo grupo no DF.</p>
              <div className="history-list">
                {concludedRooms.map((room) => (
                  <button
                    key={room.codigo}
                    type="button"
                    className="history-item"
                    onClick={() => onSelectRoom(room.codigo, '/resultado')}
                  >
                    <strong>{room.nomeRole}</strong>
                    <span>Sala {room.codigo} · Concluído</span>
                  </button>
                ))}
              </div>
            </section>
          </div>
        )}
      </div>

      {!hasConcluded && (
        <p className="home-history-footnote">
          Quando um rolê terminar a votação, o resumo e a divisão no Pix ficam salvos automaticamente no seu histórico.
        </p>
      )}

      {/* Popup com abas: Criar sala | Recebeu um código? */}
      <dialog
        ref={dialogRef}
        className="app-dialog"
        aria-labelledby="home-room-dialog-title"
        onCancel={(e) => {
          e.preventDefault();
          setModalOpen(false);
        }}
        onClick={(e) => {
          if (e.target === dialogRef.current) setModalOpen(false);
        }}
      >
        <div className="dialog-head">
          <h3 id="home-room-dialog-title">
            {modalTab === 'create' ? 'Criar novo rolê' : 'Recebeu um código?'}
          </h3>
          <button
            type="button"
            className="dialog-close"
            onClick={() => setModalOpen(false)}
          >
            Fechar
          </button>
        </div>

        <div className="modal-tabs" role="tablist" aria-label="Ação na sala">
          <button
            type="button"
            role="tab"
            aria-selected={modalTab === 'create'}
            className={`modal-tab-btn ${modalTab === 'create' ? 'active' : ''}`}
            onClick={() => {
              setModalTab('create');
              setModalError(null);
            }}
          >
            Criar sala
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={modalTab === 'join'}
            className={`modal-tab-btn ${modalTab === 'join' ? 'active' : ''}`}
            onClick={() => {
              setModalTab('join');
              setModalError(null);
            }}
          >
            Recebeu um código?
          </button>
        </div>

        {modalError && (
          <div className="inline-feedback err" role="alert" style={{ marginBottom: '12px' }}>
            {modalError}
          </div>
        )}

        {modalTab === 'create' ? (
          <form className="form-stack" onSubmit={handleCreateSubmit}>
            <div className="field">
              <label htmlFor="popupOrganizerName">Seu nome (organizador)</label>
              <input
                id="popupOrganizerName"
                type="text"
                className="text-input"
                placeholder="Ex: Marina"
                maxLength={40}
                value={organizerName}
                onChange={(e) => setOrganizerName(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="popupRoomName">Nome do rolê</label>
              <input
                id="popupRoomName"
                type="text"
                className="text-input"
                placeholder="Ex: Sextou na 109 Sul"
                maxLength={80}
                value={newRoomName}
                onChange={(e) => setNewRoomName(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="popupExpectedCount">Quantas pessoas vão participar? (incluindo você)</label>
              <input
                id="popupExpectedCount"
                type="number"
                className="text-input"
                placeholder="Ex: 4 — deixe vazio se ainda não souber"
                min={2}
                max={20}
                inputMode="numeric"
                value={expectedCount}
                onChange={(e) => setExpectedCount(e.target.value)}
              />
              <span className="hint">
                Assim que essas pessoas confirmarem os dados, as sugestões são geradas sozinhas.
                Você pode aumentar o número depois, na sala.
              </span>
            </div>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={isAdult}
                onChange={(e) => setIsAdult(e.target.checked)}
              />
              Confirmo que tenho 18 anos ou mais
            </label>
            <div className="btn-row">
              <button type="submit" className="btn-primary" disabled={submitting}>
                {submitting ? 'Criando sala…' : 'Gerar sala e código →'}
              </button>
            </div>

            {createdRoomCode && (
              <div className="code-box">
                <div>
                  <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--muted)' }}>
                    Sala pronta! Compartilhe o código:
                  </div>
                  <code>{createdRoomCode}</code>
                </div>
                <div className="btn-row">
                  <button type="button" className="btn-secondary" onClick={copyRoomLink}>
                    Copiar link
                  </button>
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={() => {
                      setModalOpen(false);
                      onSelectRoom(createdRoomCode, '/meus-dados');
                    }}
                  >
                    Ir para Meus dados →
                  </button>
                </div>
              </div>
            )}
          </form>
        ) : (
          <form className="form-stack" onSubmit={handleJoinSubmit}>
            <p className="card-sub">
              Cole o código enviado no WhatsApp para preencher seus horários secretos direto na sala.
            </p>
            <div className="field">
              <label htmlFor="popupJoinCode">Código da sala</label>
              <input
                id="popupJoinCode"
                type="text"
                className="text-input"
                placeholder="Ex: ROLE-7KQ2 ou 7KQ2"
                maxLength={12}
                value={joinCode}
                onChange={(e) => setJoinCode(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn-primary" disabled={submitting}>
              {submitting ? 'Buscando sala…' : 'Entrar na sala →'}
            </button>
          </form>
        )}
      </dialog>
    </main>
  );
}
