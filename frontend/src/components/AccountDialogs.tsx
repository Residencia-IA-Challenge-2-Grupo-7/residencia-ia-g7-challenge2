import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import {
  ApiError,
  atualizarMeuPerfil,
  buildInviteUrl,
} from '../api/salasApi';
import { urlFonteVerificavel } from '../utils/fonteVerificavel';
import {
  TRANSPORT_MODES,
  type AuthUser,
  type ModalKind,
  type TikTokPreviewData,
} from '../types/role';
import { REGIOES_DATALIST_ID } from '../data/regioesDf';

const TRANSPORTS = TRANSPORT_MODES;

interface DialogWrapperProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
}

function ModalDialog({ open, onClose, title, children }: DialogWrapperProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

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
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
    >
      <div className="dialog-head">
        <h3 id={titleId}>{title}</h3>
        <button type="button" className="dialog-close" aria-label={`Fechar ${title}`} onClick={onClose}>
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
  user: AuthUser | null;
  authToken: string | null;
  tiktokData: TikTokPreviewData | null;
  onUserUpdated: (user: AuthUser) => void;
  onLogout: () => void;
  onClose: () => void;
  onToast: (message: string) => void;
}

export function AccountDialogs({
  activeModal,
  roomCode,
  user,
  authToken,
  tiktokData,
  onUserUpdated,
  onLogout,
  onClose,
  onToast,
}: AccountDialogsProps) {
  // Profile edit fields
  const [editName, setEditName] = useState(user?.nome ?? '');
  const [editNeighborhood, setEditNeighborhood] = useState(user?.bairro_padrao ?? '');
  const [editTransport, setEditTransport] = useState(user?.transporte_padrao ?? 'Uber / 99');
  const [profileBusy, setProfileBusy] = useState(false);
  const [profileError, setProfileError] = useState<string | null>(null);

  useEffect(() => {
    if (user) {
      setEditName(user.nome);
      setEditNeighborhood(user.bairro_padrao);
      setEditTransport(user.transporte_padrao);
    }
  }, [user]);

  useEffect(() => {
    setProfileError(null);
  }, [activeModal]);

  const inviteUrl = buildInviteUrl(roomCode);

  const copyInvite = () => {
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(inviteUrl).catch(() => {});
    }
    onClose();
    onToast('Link de convite copiado!');
  };

  const handleProfileSave = async (e: FormEvent) => {
    e.preventDefault();
    if (!authToken) return;
    setProfileError(null);
    setProfileBusy(true);
    try {
      const res = await atualizarMeuPerfil(authToken, {
        nome: editName.trim(),
        bairro_padrao: editNeighborhood.trim(),
        transporte_padrao: editTransport,
      });
      onUserUpdated(res.usuario);
      onClose();
      onToast('Conta atualizada!');
    } catch (err) {
      setProfileError(err instanceof ApiError ? err.message : 'Erro ao atualizar perfil.');
    } finally {
      setProfileBusy(false);
    }
  };

  return (
    <>
      <ModalDialog
        open={activeModal === 'profile' && user !== null}
        onClose={onClose}
        title="Meu Perfil"
      >
        {user && (
          <form className="form-stack" onSubmit={handleProfileSave}>
            <p style={{ fontSize: '13px', color: 'var(--muted)', fontWeight: 600 }}>
              Conectado como <strong>{user.email}</strong>
            </p>
            {profileError && (
              <div className="inline-feedback err" role="alert">
                {profileError}
              </div>
            )}
            <div className="field">
              <label htmlFor="profileEditName">Nome exibido para a turma</label>
              <input
                id="profileEditName"
                type="text"
                autoComplete="name"
                className="text-input"
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="profileEditNeighborhood">Bairro base em Brasília</label>
              <input
                id="profileEditNeighborhood"
                type="text"
                className="text-input"
                list={REGIOES_DATALIST_ID}
                autoComplete="off"
                placeholder="Ex.: Asa Norte, Taguatinga, Guará…"
                value={editNeighborhood}
                onChange={(e) => setEditNeighborhood(e.target.value)}
              />
            </div>
            <div className="field">
              <span className="field-label-text" id="profileTransportLabel">Transporte padrão</span>
              <div className="chip-toggles" role="group" aria-labelledby="profileTransportLabel">
                {TRANSPORTS.map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    aria-pressed={editTransport === mode}
                    className={`chip-toggle ${editTransport === mode ? 'selected' : ''}`}
                    onClick={() => setEditTransport(mode)}
                  >
                    {mode}
                  </button>
                ))}
              </div>
            </div>
            <div className="btn-row" style={{ justifyContent: 'space-between' }}>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  onLogout();
                  onClose();
                }}
              >
                Sair da conta
              </button>
              <button type="submit" className="btn-primary" disabled={profileBusy}>
                {profileBusy ? 'Salvando…' : 'Salvar alterações'}
              </button>
            </div>
          </form>
        )}
      </ModalDialog>

      <ModalDialog
        open={activeModal === 'invite'}
        onClose={onClose}
        title={`Convidar para a Sala #${roomCode}`}
      >
        <p style={{ fontSize: '13px', color: 'var(--muted)', fontWeight: 500, marginBottom: '12px' }}>
          Quem abrir esse link entra direto no preenchimento secreto sem precisar criar conta.
        </p>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <input
            type="text"
            className="text-input"
            aria-label="Link de convite da sala"
            style={{ flex: '1 1 200px', minWidth: 0 }}
            value={inviteUrl}
            readOnly
          />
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
        {tiktokData && (() => {
          const safeUrl = urlFonteVerificavel(tiktokData.url);
          return (
            <>
              <div className="tiktok-mock">
                <span className="tiktok-mock-badge">{tiktokData.handle}</span>
                <strong style={{ fontSize: '16px' }}>{tiktokData.subtitle}</strong>
                <p style={{ fontSize: '13.5px', color: 'var(--aqua)', lineHeight: 1.45 }}>
                  {tiktokData.description}
                </p>
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', flexWrap: 'wrap' }}>
                {safeUrl && (
                  <a
                    href={safeUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn-primary"
                  >
                    {tiktokData.linkRotulo ?? 'Abrir vídeo no TikTok ↗'}
                  </a>
                )}
                <button type="button" className="btn-secondary" onClick={onClose}>
                  Voltar para votação
                </button>
              </div>
            </>
          );
        })()}
      </ModalDialog>
    </>
  );
}
