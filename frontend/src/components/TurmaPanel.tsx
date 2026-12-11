import type { ReactNode } from 'react';
import type { FriendMember } from '../types/role';

export interface StageSummaryItem {
  id: string;
  label: string;
  value: string;
}

interface TurmaPanelProps {
  title: string;
  members: FriendMember[];
  privacyNote?: string;
  rightBadge?: string;
  onInvite?: () => void;
  /** Contadores agregados do funil da sala (#217): só totais por etapa, sem dado individual novo. */
  stageSummary?: StageSummaryItem[];
  /** Ação por pessoa (ex.: Sair/Remover na Tela 3, issue #216); sem ela, a linha fica como antes. */
  memberAction?: (member: FriendMember) => ReactNode;
  /** Conteúdo abaixo da turma (ex.: Apagar sala do organizador). */
  footer?: ReactNode;
}

export function TurmaPanel({
  title,
  members,
  privacyNote,
  rightBadge,
  onInvite,
  stageSummary,
  memberAction,
  footer,
}: TurmaPanelProps) {
  return (
    <div>
      <div className="turma-head">
        <h3>{title}</h3>
        {onInvite ? (
          <button type="button" className="btn-compact" onClick={onInvite}>
            + Convidar
          </button>
        ) : rightBadge ? (
          <span className="info-tag ok">{rightBadge}</span>
        ) : null}
      </div>

      {stageSummary && stageSummary.length > 0 && (
        <div className="btn-row" role="status" aria-label="Estágios da sala" style={{ marginBottom: '8px' }}>
          {stageSummary.map((item) => (
            <span key={item.id} className="info-tag">
              {item.label}: <strong>{item.value}</strong>
            </span>
          ))}
        </div>
      )}

      <div className="friends-list">
        {members.map((member) => (
          <div key={member.id} className="friend-row">
            <div className={`friend-avatar ${member.avatarClass}`}>{member.initials}</div>
            <div className="friend-info">
              <strong>{member.name}</strong>
              <span>{member.statusLine}</span>
            </div>
            <span
              className={`info-tag ${member.tagTone === 'default' ? '' : member.tagTone}`}
            >
              {member.tagText}
            </span>
            {memberAction?.(member)}
          </div>
        ))}
      </div>

      {footer}
      {privacyNote && <p className="privacy-note">{privacyNote}</p>}
    </div>
  );
}
