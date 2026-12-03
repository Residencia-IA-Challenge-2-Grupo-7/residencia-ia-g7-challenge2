import type { FriendMember } from '../types/role';

interface TurmaPanelProps {
  title: string;
  members: FriendMember[];
  privacyNote?: string;
  rightBadge?: string;
  onInvite?: () => void;
}

export function TurmaPanel({
  title,
  members,
  privacyNote,
  rightBadge,
  onInvite,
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
          </div>
        ))}
      </div>

      {privacyNote && <p className="privacy-note">{privacyNote}</p>}
    </div>
  );
}
