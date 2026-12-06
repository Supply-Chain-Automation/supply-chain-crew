import { Link } from 'react-router-dom';
import type { Approval, EventSummary } from '../api/types';
import { formatCountdown, formatInr, formatInrCompact, formatRelative } from '../lib/format';
import { FamilyChip, ScopeChip, SeverityChip, StatusChip } from './ui';

export function EventRow({ e, to, approval }: { e: EventSummary; to: string; approval?: Approval | null }) {
  const leadNews = e.news?.sources?.find((s) => s.title);
  const newsText = leadNews
    ? `${leadNews.outlet ?? leadNews.domain}${leadNews.age_days != null ? ` (${Math.round(leadNews.age_days)}d ago)` : ''}: ${leadNews.title}`
    : e.news?.summary;
  return (
    <Link className="item" to={to}>
      <div className="row spread" style={{ alignItems: 'flex-start', flexWrap: 'nowrap' }}>
        <div style={{ minWidth: 0 }}>
          <div className="title">{e.title}{e.updated && <span className="new"> &nbsp;Updated</span>}</div>
          <div className="mono faint" style={{ marginTop: 4 }}>{e.event_id}</div>
        </div>
        {e.total_inr > 0 && (
          <div style={{ textAlign: 'right', flexShrink: 0 }}>
            <div className="big" aria-label={`Total ${formatInr(e.total_inr)}`}>{formatInrCompact(e.total_inr)}</div>
            <div className="mono faint" style={{ fontSize: 11, marginTop: 3 }}>{formatInr(e.total_inr)}</div>
          </div>
        )}
      </div>
      {newsText && <p className="snippet">{newsText}</p>}
      {e.impact_line && <p className="impact-line">{e.impact_line}</p>}
      <div className="chips">
        <FamilyChip family={e.family} />
        <ScopeChip scope={e.scope} />
        <SeverityChip severity={e.severity} />
        <StatusChip e={e} approval={approval} />
        {e.news?.outlets != null && (
          <span className={`chip ${e.news.confirmed ? 'ok' : 'warn'}`}>
            <span className="pip" aria-hidden="true" />
            <span>{e.news.outlets} {e.news.outlets === 1 ? 'outlet' : 'outlets'}</span>
          </span>
        )}
      </div>
      <div className="meta">
        {e.worst_case_delay_days != null && e.worst_case_delay_days > 0 && <span>Assumed delay {e.worst_case_delay_days} days</span>}
        <span>{e.parts_count} {e.parts_count === 1 ? 'part' : 'parts'}</span><span>{e.rfq_count} {e.rfq_count === 1 ? 'RFQ' : 'RFQs'}</span>
        <span>Updated {formatRelative(e.updated_at)}</span>
        {e.seconds_left != null && e.seconds_left < 0 && <span>Window passed {formatCountdown(-e.seconds_left)} ago</span>}
      </div>
    </Link>
  );
}
