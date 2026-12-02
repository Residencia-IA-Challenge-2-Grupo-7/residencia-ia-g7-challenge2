import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  ApiError,
  atualizarMeuPerfil,
  buildInviteUrl,
  cadastrarUsuario,
  loginUsuario,
  safeHttpUrl,
} from '../api/salasApi';
import type {
  AuthResponse,
  AuthUser,
  ModalKind,
  TikTokPreviewData,
  TransportMode,
} from '../types/role';

const TRANSPORTS: TransportMode[] = ['Uber / 99', 'Metrô DF', 'Carro próprio'];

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
  user: AuthUser | null;
  authToken: string | null;
  tiktokData: TikTokPreviewData | null;
  onAuthSuccess: (res: AuthResponse) => void;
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
  onAuthSuccess,
  onUserUpdated,
  onLogout,
  onClose,
  onToast,
}: AccountDialogsProps) {
  const [authTab, setAuthTab] = useState<'login' | 'signup'>('login');
  const [authError, setAuthError] = useState<string | null>(null);
  const [authBusy, setAuthBusy] = useState(false);

  // Login fields
  const [loginEmail, setLoginEmail] = useState('');
  const [loginPassword, setLoginPassword] = useState('');

  // Signup fields
  const [signupName, setSignupName] = useState('');
  const [signupEmail, setSignupEmail] = useState('');
  const [signupPassword, setSignupPassword] = useState('');
  const [signupNeighborhood, setSignupNeighborhood] = useState('Asa Norte (SQN 208)');
  const [signupTransport, setSignupTransport] = useState<TransportMode>('Uber / 99');
  const [signupAdult, setSignupAdult] = useState(true);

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
    setAuthError(null);
    setProfileError(null);
  }, [activeModal, authTab]);

  const inviteUrl = buildInviteUrl(roomCode);

  const copyInvite = () => {
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(inviteUrl).catch(() => {});
    }
    onClose();
    onToast('Link de convite copiado!');
  };

  const handleLoginSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    setAuthBusy(true);
    try {
      const res = await loginUsuario(loginEmail.trim(), loginPassword);
      onAuthSuccess(res);
      setLoginPassword('');
      onClose();
      onToast(`Bem-vindo(a) de volta, ${res.usuario.nome.split(' ')[0]}!`);
    } catch (err) {
      setAuthError(err instanceof ApiError ? err.message : 'Não foi possível entrar agora.');
    } finally {
      setAuthBusy(false);
    }
  };

  const handleSignupSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    if (!signupAdult) {
      setAuthError('O Orquestrador de Rolês é exclusivo para maiores de 18 anos.');
      return;
    }
    setAuthBusy(true);
    try {
      const res = await cadastrarUsuario({
        nome: signupName.trim(),
        email: signupEmail.trim(),
        senha: signupPassword,
        maior_de_idade: true,
        bairro_padrao: signupNeighborhood.trim(),
        transporte_padrao: signupTransport,
      });
      onAuthSuccess(res);
      setSignupPassword('');
      onClose();
      onToast(`Conta criada! Olá, ${res.usuario.nome.split(' ')[0]}!`);
    } catch (err) {
      setAuthError(err instanceof ApiError ? err.message : 'Não foi possível criar sua conta.');
    } finally {
      setAuthBusy(false);
    }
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
        open={activeModal === 'auth'}
        onClose={onClose}
        title={authTab === 'login' ? 'Entrar na sua conta' : 'Criar conta grátis'}
      >
        <div className="modal-tabs" role="tablist" aria-label="Autenticação">
          <button
            type="button"
            role="tab"
            aria-selected={authTab === 'login'}
            className={`modal-tab-btn ${authTab === 'login' ? 'active' : ''}`}
            onClick={() => setAuthTab('login')}
          >
            Entrar
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={authTab === 'signup'}
            className={`modal-tab-btn ${authTab === 'signup' ? 'active' : ''}`}
            onClick={() => setAuthTab('signup')}
          >
            Criar conta
          </button>
        </div>

        {authError && (
          <div className="inline-feedback err" role="alert" style={{ marginBottom: '12px' }}>
            {authError}
          </div>
        )}

        {authTab === 'login' ? (
          <form className="form-stack" onSubmit={handleLoginSubmit}>
            <div className="field">
              <label htmlFor="authLoginEmail">E-mail</label>
              <input
                id="authLoginEmail"
                type="email"
                className="text-input"
                placeholder="seuemail@exemplo.com"
                value={loginEmail}
                onChange={(e) => setLoginEmail(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="authLoginPass">Senha</label>
              <input
                id="authLoginPass"
                type="password"
                className="text-input"
                placeholder="••••••"
                value={loginPassword}
                onChange={(e) => setLoginPassword(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn-primary" disabled={authBusy}>
              {authBusy ? 'Entrando…' : 'Entrar →'}
            </button>
          </form>
        ) : (
          <form className="form-stack" onSubmit={handleSignupSubmit}>
            <div className="field">
              <label htmlFor="authSignupName">Seu nome</label>
              <input
                id="authSignupName"
                type="text"
                className="text-input"
                placeholder="Ex: Marina Costa"
                maxLength={60}
                value={signupName}
                onChange={(e) => setSignupName(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="authSignupEmail">E-mail</label>
              <input
                id="authSignupEmail"
                type="email"
                className="text-input"
                placeholder="marina@exemplo.com"
                value={signupEmail}
                onChange={(e) => setSignupEmail(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="authSignupPass">Senha (mín. 6 caracteres)</label>
              <input
                id="authSignupPass"
                type="password"
                className="text-input"
                minLength={6}
                placeholder="Crie uma senha"
                value={signupPassword}
                onChange={(e) => setSignupPassword(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="authSignupNeighborhood">Bairro padrão no DF</label>
              <input
                id="authSignupNeighborhood"
                type="text"
                className="text-input"
                value={signupNeighborhood}
                onChange={(e) => setSignupNeighborhood(e.target.value)}
              />
            </div>
            <div className="field">
              <label>Transporte padrão</label>
              <div className="chip-toggles">
                {TRANSPORTS.map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    className={`chip-toggle ${signupTransport === mode ? 'selected' : ''}`}
                    onClick={() => setSignupTransport(mode)}
                  >
                    {mode}
                  </button>
                ))}
              </div>
            </div>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={signupAdult}
                onChange={(e) => setSignupAdult(e.target.checked)}
              />
              Confirmo que tenho 18 anos ou mais (RF-01)
            </label>
            <button type="submit" className="btn-primary" disabled={authBusy}>
              {authBusy ? 'Criando conta…' : 'Criar conta e entrar →'}
            </button>
          </form>
        )}
      </ModalDialog>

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
                value={editNeighborhood}
                onChange={(e) => setEditNeighborhood(e.target.value)}
              />
            </div>
            <div className="field">
              <label>Transporte padrão</label>
              <div className="chip-toggles">
                {TRANSPORTS.map((mode) => (
                  <button
                    key={mode}
                    type="button"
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
        {tiktokData && (() => {
          const safeUrl = safeHttpUrl(tiktokData.url);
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
                    Abrir vídeo no TikTok ↗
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
