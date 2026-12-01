import type { AppRoute, ModalKind } from '../types/role';

interface TopbarProps {
  badgeText: string;
  currentRoute: AppRoute;
  onNavigate: (route: AppRoute) => void;
  onOpenModal: (modal: Exclude<ModalKind, null>) => void;
}

export function Topbar({ badgeText, currentRoute, onNavigate, onOpenModal }: TopbarProps) {
  return (
    <header className="topbar">
      <div className="topbar-left">
        <button
          type="button"
          className="brand-link"
          title="Qual o Plano? — Início"
          onClick={() => onNavigate('/')}
        >
          <img src="/assets/logos/carro_icone_64.png" alt="" className="brand-icon" />
          <img src="/assets/logos/logo_nome_220.png" alt="Qual o Plano?" className="brand-wordmark" />
        </button>
        <div className="brand-divider" aria-hidden="true" />
        <span className="room-badge-top">{badgeText}</span>
      </div>

      <nav className="topbar-right" aria-label="Menu principal">
        <button
          type="button"
          className={`nav-pill ${currentRoute === '/' ? 'active' : ''}`}
          onClick={() => onNavigate('/')}
        >
          Meus Rolês
        </button>
        <button
          type="button"
          className={`nav-pill ${currentRoute === '/como-funciona' ? 'active' : ''}`}
          onClick={() => onNavigate('/como-funciona')}
        >
          Como funciona
        </button>
        <button type="button" className="nav-pill" onClick={() => onOpenModal('profile')}>
          Perfil
        </button>
        <button
          type="button"
          className="icon-btn"
          onClick={() => onOpenModal('notif')}
          title="Notificações"
          aria-label="Notificações"
        >
          🔔
          <span className="notif-dot" aria-hidden="true" />
        </button>
        <button
          type="button"
          className="icon-btn"
          onClick={() => onOpenModal('settings')}
          title="Configurações"
          aria-label="Configurações"
        >
          ⚙️
        </button>
        <button
          type="button"
          className="avatar-btn"
          onClick={() => onOpenModal('profile')}
          title="Conta de Marina"
        >
          ME
        </button>
      </nav>
    </header>
  );
}
