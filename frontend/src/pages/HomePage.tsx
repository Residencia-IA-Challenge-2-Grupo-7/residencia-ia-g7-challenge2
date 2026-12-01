import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ACTIVE_GROUPS, HISTORY_ITEMS } from '../data/mockRoom';
import type { AppRoute, RoomModalTab } from '../types/role';

interface HomePageProps {
  roomName: string;
  createdRoomCode: string | null;
  onCreateRoom: (name: string, windowText: string) => string;
  onJoinCode: (code: string) => void;
  onNavigate: (route: AppRoute) => void;
  onToast: (message: string) => void;
}

export function HomePage({
  roomName,
  createdRoomCode,
  onCreateRoom,
  onJoinCode,
  onNavigate,
  onToast,
}: HomePageProps) {
  const [modalOpen, setModalOpen] = useState(false);
  const [modalTab, setModalTab] = useState<RoomModalTab>('create');
  const [newRoomName, setNewRoomName] = useState(roomName);
  const [windowHint, setWindowHint] = useState('Esta semana (Sex a Dom)');
  const [secretBudget, setSecretBudget] = useState(true);
  const [joinCode, setJoinCode] = useState('');
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (modalOpen && !dlg.open) dlg.showModal();
    else if (!modalOpen && dlg.open) dlg.close();
  }, [modalOpen]);

  const openRoomPopup = (tab: RoomModalTab) => {
    setModalTab(tab);
    setModalOpen(true);
  };

  const handleCreateSubmit = (e: FormEvent) => {
    e.preventDefault();
    const cleaned = newRoomName.trim() || 'Rolê da Turma';
    const generated = onCreateRoom(cleaned, windowHint);
    onToast(`Sala "${cleaned}" criada! Código ${generated}`);
  };

  const handleJoinSubmit = (e: FormEvent) => {
    e.preventDefault();
    const code = joinCode.trim().toUpperCase();
    if (!code) return;
    onJoinCode(code);
    setModalOpen(false);
    onToast(`Entrando na sala ${code}...`);
    onNavigate('/meus-dados');
  };

  const copyRoomLink = () => {
    const code = createdRoomCode ?? 'BSB-842';
    const url = `${window.location.origin}/?sala=${code}`;
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(url).catch(() => {});
    }
    onToast(`Link copiado: ${url}`);
  };

  return (
    <div className="home-workspace">
      <div className="page-head">
        <div>
          <h1>Qual o Plano, Marina?</h1>
          <p>Crie um novo rolê, entre com um código ou acompanhe seus grupos ativos no DF.</p>
        </div>
        <span className="info-tag ok">Sem login obrigatório para convidados</span>
      </div>

      <div className="home-columns">
        {/* Esquerda: Criar sala ou Entrar em existente (abre popup) + DEMO */}
        <div className="home-col-stack">
          <section className="panel-card stretch">
            <div className="card-header">
              <h2>Começar um rolê</h2>
              <span className="info-tag melon">Novo ou convite</span>
            </div>
            <p className="card-sub">
              Abra uma sala nova para o grupo decidir sem climão ou entre direto com o código que
              mandaram no WhatsApp.
            </p>

            <div className="home-action-stack">
              <button
                type="button"
                className="btn-primary"
                onClick={() => openRoomPopup('create')}
              >
                + Criar nova sala
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => openRoomPopup('join')}
              >
                Entrar em sala existente
              </button>
            </div>

            {createdRoomCode && (
              <div className="code-box" style={{ marginTop: 'auto' }}>
                <div>
                  <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--muted)' }}>
                    Última sala criada:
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
                    onClick={() => onNavigate('/meus-dados')}
                  >
                    Meus dados →
                  </button>
                </div>
              </div>
            )}
          </section>

          <div className="demo-strip">
            <div>
              <strong>Quer testar o fluxo completo?</strong>
              <span>Simule uma votação com a turma em Brasília.</span>
            </div>
            <button
              type="button"
              className="btn-primary"
              onClick={() => onNavigate('/votacao')}
            >
              Abrir DEMO →
            </button>
          </div>
        </div>

        {/* Meio: Meus grupos ativos em destaque */}
        <div className="home-col-stack">
          <section className="panel-card stretch groups-hero-card">
            <div className="groups-hero-head">
              <div>
                <h2>Meus grupos ativos</h2>
                <p className="card-sub">
                  Entre em uma sala para votar, preencher horários ou conferir o destino fechado.
                </p>
              </div>
              <span className="info-tag">{ACTIVE_GROUPS.length} salas no ar</span>
            </div>
            <div className="groups-list">
              {ACTIVE_GROUPS.map((group) => (
                <button
                  key={group.id}
                  type="button"
                  className={`group-item group-tone-${group.badgeTone}`}
                  onClick={() => onNavigate(group.targetRoute)}
                >
                  <div className="group-main">
                    <strong>{group.name}</strong>
                    <span>{group.subtitle}</span>
                  </div>
                  <span
                    className={`info-tag ${group.badgeTone === 'default' ? '' : group.badgeTone}`}
                  >
                    {group.badgeText}
                  </span>
                </button>
              ))}
            </div>
          </section>
        </div>

        {/* Direita: Histórico de rolês */}
        <div className="home-col-stack">
          <section className="panel-card stretch">
            <div className="card-header">
              <h2>Histórico de rolês</h2>
              <span className="info-tag ok">Concluídos</span>
            </div>
            <p className="card-sub">Últimos encontros fechados pelo grupo no DF.</p>
            <div className="history-list">
              {HISTORY_ITEMS.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className="history-item"
                  onClick={() => item.route && onNavigate(item.route)}
                >
                  <strong>{item.title}</strong>
                  <span>{item.meta}</span>
                </button>
              ))}
            </div>
          </section>
        </div>
      </div>

      {/* Popup com abas: Criar sala | Recebeu um código? */}
      <dialog
        ref={dialogRef}
        className="app-dialog"
        onCancel={(e) => {
          e.preventDefault();
          setModalOpen(false);
        }}
        onClick={(e) => {
          if (e.target === dialogRef.current) setModalOpen(false);
        }}
      >
        <div className="dialog-head">
          <h3>{modalTab === 'create' ? 'Criar novo rolê' : 'Recebeu um código?'}</h3>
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
            onClick={() => setModalTab('create')}
          >
            Criar sala
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={modalTab === 'join'}
            className={`modal-tab-btn ${modalTab === 'join' ? 'active' : ''}`}
            onClick={() => setModalTab('join')}
          >
            Recebeu um código?
          </button>
        </div>

        {modalTab === 'create' ? (
          <form className="form-stack" onSubmit={handleCreateSubmit}>
            <div className="field">
              <label htmlFor="popupRoomName">Nome do rolê</label>
              <input
                id="popupRoomName"
                type="text"
                className="text-input"
                placeholder="Ex: Sextou na 109 Sul"
                value={newRoomName}
                onChange={(e) => setNewRoomName(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="popupRoomWhen">Janela sugerida</label>
              <input
                id="popupRoomWhen"
                type="text"
                className="text-input"
                value={windowHint}
                onChange={(e) => setWindowHint(e.target.value)}
              />
            </div>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={secretBudget}
                onChange={(e) => setSecretBudget(e.target.checked)}
              />
              Manter orçamento e região individuais em sigilo
            </label>
            <div className="btn-row">
              <button type="submit" className="btn-primary">
                Gerar sala e código →
              </button>
            </div>

            {createdRoomCode && (
              <div className="code-box">
                <div>
                  <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--muted)' }}>
                    Sala pronta! Compartilhe:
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
                      onNavigate('/meus-dados');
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
                placeholder="Ex: BSB-429"
                maxLength={12}
                value={joinCode}
                onChange={(e) => setJoinCode(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn-primary">
              Entrar na sala →
            </button>
          </form>
        )}
      </dialog>
    </div>
  );
}
