import { useEffect, useRef } from 'react';
import type { ModalKind, ProfilePreferences, TikTokPreviewData } from '../types/role';

interface DialogWrapperProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
}

function ModalDialog({ open, onClose, title, children }: DialogWrapperProps) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dlg = ref.current;
    if (!dlg) return;
    if (open && !dlg.open) {
      dlg.showModal();
    } else if (!open && dlg.open) {
      dlg.close();
    }
  }, [open]);

  return (
    <dialog
      ref={ref}
      className="app-dialog"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
    >
      <div className="dialog-head">
        <h3>{title}</h3>
        <button type="button" className="dialog-close" onClick={onClose}>
          Fechar
        </button>
      </div>
      {children}
    </dialog>
  );
}

interface AccountDialogsProps {
  activeModal: ModalKind;
  roomCode: string;
  profile: ProfilePreferences;
  tiktokData: TikTokPreviewData | null;
  onUpdateProfile: (next: ProfilePreferences) => void;
  onClose: () => void;
  onToast: (message: string) => void;
}

export function AccountDialogs({
  activeModal,
  roomCode,
  profile,
  tiktokData,
  onUpdateProfile,
  onClose,
  onToast,
}: AccountDialogsProps) {
  const inviteUrl = `https://orquestrador-roles.onrender.com/sala/${roomCode}`;

  const copyInvite = () => {
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(inviteUrl).catch(() => {});
    }
    onClose();
    onToast('Link de convite copiado!');
  };

  return (
    <>
      <ModalDialog open={activeModal === 'profile'} onClose={onClose} title="Meu Perfil">
        <p style={{ fontSize: '13px', color: 'var(--muted)', fontWeight: 500, marginBottom: '14px' }}>
          Preferências padrão usadas quando você entra em uma sala nova.
        </p>
        <div className="form-stack">
          <div className="field">
            <label>Nome exibido para a turma</label>
            <input
              type="text"
              className="text-input"
              value={profile.displayName}
              onChange={(e) => onUpdateProfile({ ...profile, displayName: e.target.value })}
            />
          </div>
          <div className="field">
            <label>Bairro base em Brasília</label>
            <input
              type="text"
              className="text-input"
              value={profile.homeNeighborhood}
              onChange={(e) => onUpdateProfile({ ...profile, homeNeighborhood: e.target.value })}
            />
          </div>
          <div className="field">
            <label>Transporte padrão</label>
            <input
              type="text"
              className="text-input"
              value={profile.defaultTransport}
              onChange={(e) => onUpdateProfile({ ...profile, defaultTransport: e.target.value })}
            />
          </div>
          <button
            type="button"
            className="btn-primary"
            onClick={() => {
              onClose();
              onToast('Perfil atualizado!');
            }}
          >
            Salvar alterações
          </button>
        </div>
      </ModalDialog>

      <ModalDialog open={activeModal === 'notif'} onClose={onClose} title="Notificações">
        <div className="history-list">
          <div className="history-item">
            <strong>Sexta da Galera · Votação quase fechando</strong>
            <span>João, Pedro e Bia já votaram. Falta o seu voto.</span>
          </div>
          <div className="history-item">
            <strong>Café Pós-Prova · Lembrete</strong>
            <span>Preencha seus horários de manhã e tarde até quinta.</span>
          </div>
        </div>
      </ModalDialog>

      <ModalDialog open={activeModal === 'settings'} onClose={onClose} title="Configurações">
        <div className="form-stack">
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={profile.whatsappSummary}
              onChange={(e) =>
                onUpdateProfile({ ...profile, whatsappSummary: e.target.checked })
              }
            />
            Receber resumo do rolê vencedor no WhatsApp
          </label>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={profile.hideIndividualBudget}
              onChange={(e) =>
                onUpdateProfile({ ...profile, hideIndividualBudget: e.target.checked })
              }
            />
            Ocultar meu orçamento individual em todas as salas
          </label>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => {
              onClose();
              onToast('Preferências salvas.');
            }}
          >
            Concluir
          </button>
        </div>
      </ModalDialog>

      <ModalDialog
        open={activeModal === 'invite'}
        onClose={onClose}
        title={`Convidar para a Sala #${roomCode}`}
      >
        <p style={{ fontSize: '13px', color: 'var(--muted)', fontWeight: 500, marginBottom: '12px' }}>
          Quem abrir esse link entra direto no preenchimento secreto sem precisar criar conta.
        </p>
        <div style={{ display: 'flex', gap: '8px' }}>
          <input type="text" className="text-input" value={inviteUrl} readOnly />
          <button type="button" className="btn-primary" onClick={copyInvite}>
            Copiar
          </button>
        </div>
      </ModalDialog>

      <ModalDialog
        open={activeModal === 'tiktok' && tiktokData !== null}
        onClose={onClose}
        title={tiktokData?.title ?? 'TikTok'}
      >
        {tiktokData && (
          <>
            <div className="tiktok-mock">
              <span className="tiktok-mock-badge">{tiktokData.handle}</span>
              <strong style={{ fontSize: '16px' }}>{tiktokData.subtitle}</strong>
              <p style={{ fontSize: '13.5px', color: 'var(--aqua)', lineHeight: 1.45 }}>
                {tiktokData.description}
              </p>
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <button type="button" className="btn-secondary" onClick={onClose}>
                Voltar para votação
              </button>
            </div>
          </>
        )}
      </ModalDialog>
    </>
  );
}
