import { useEffect, useRef, useState, type ReactNode } from 'react';
import { X, ChevronLeft, ChevronRight, RefreshCw, Activity } from 'lucide-react';
import {
  securityRead,
  fetchSecurityEmailUsage,
  type LoginAttemptRecord,
  type SecurityUserRecord,
  type SecurityAuditLogRecord,
  type ResourceSnapshot,
  type SecurityEmailUsageRecord,
} from '../services/securityApi';
import { PORTAL_CATALOG } from '../types/auth';
import './auditor.css';

const dateFormat = new Intl.DateTimeFormat('en-IN', {
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
  timeZone: 'Asia/Kolkata',
});
export function stamp(value?: string | null) {
  if (!value) return '—';
  // SQLite serializes UTC timestamps without an offset.
  const date = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z');
  return Number.isNaN(date.getTime()) ? '—' : dateFormat.format(date);
}
function label(value: string) {
  return value.replace(/[_.]+/g, ' ').replace(/^./, (c) => c.toUpperCase());
}
function Panel({ title, children, close }: { title: string; children: ReactNode; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = ref.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return (
    <dialog ref={ref} className="iam-panel" aria-label={title} onCancel={close}>
      <div className="iam-heading">
        <h2>{title}</h2>
        <button onClick={close} aria-label="Close panel">
          <X size={20} />
        </button>
      </div>
      {children}
    </dialog>
  );
}

export function AccountPanel({
  account: u,
  status,
  role,
  close,
  edit,
  history,
  disableTotp,
  removeUser,
}: {
  account: SecurityUserRecord;
  status: string;
  role: string;
  close: () => void;
  edit?: () => void;
  history: () => void;
  disableTotp?: () => void;
  removeUser?: () => void;
}) {
  const portals = u.allowed_dashboards?.length
    ? u.allowed_dashboards
    : [u.role === 'admin' ? ('security-auditor' as const) : ('command-center' as const)];
  return (
    <Panel title="Account details" close={close}>
      <h3>{u.full_name}</h3>
      <p>@{u.username}</p>
      <dl>
        <dt>Account status</dt>
        <dd>{label(status)}</dd>
        <dt>Role</dt>
        <dd>{role}</dd>
        <dt>Portal access</dt>
        <dd>{portals.map((id) => PORTAL_CATALOG[id]?.label ?? id).join(' · ')}</dd>
        <dt>Authenticator</dt>
        <dd>{u.totp_enabled == null ? 'Unknown' : u.totp_enabled ? 'Enabled' : 'Disabled'}</dd>
        <dt>Department</dt>
        <dd>{u.department || '—'}</dd>
        <dt>Location</dt>
        <dd>{u.location || '—'}</dd>
        <dt>Email</dt>
        <dd>{u.email}</dd>
        <dt>Phone</dt>
        <dd>{u.phone_number || '—'}</dd>
      </dl>
      <h3>Access history · IST</h3>
      <dl>
        <dt>Created</dt>
        <dd>{stamp(u.created_at)}</dd>
        <dt>Approved by</dt>
        <dd>{u.approved_by || '—'}</dd>
        <dt>Last sign-in</dt>
        <dd>{stamp(u.last_signed_in_at)}</dd>
        <dt>Last IP address</dt>
        <dd>{u.last_signed_in_ip || '—'}</dd>
        <dt>Failed attempts</dt>
        <dd>{u.failed_attempts_count ?? '—'}</dd>
        {u.is_locked && (
          <>
            <dt>Block reason</dt>
            <dd>{u.locked_reason || '—'}</dd>
          </>
        )}
        {u.is_revoked && (
          <>
            <dt>Revoked by</dt>
            <dd>{u.revoked_by || '—'}</dd>
            <dt>Reason</dt>
            <dd>{u.revoked_reason || '—'}</dd>
          </>
        )}
      </dl>
      {(disableTotp || removeUser) && (
        <section className="iam-security-actions" aria-labelledby="account-security-actions">
          <div>
            <h3 id="account-security-actions">Security actions</h3>
            <p>Changes here take effect immediately for this account.</p>
          </div>
          {disableTotp && (
            <button type="button" className="iam-action iam-action-warning" onClick={disableTotp}>
              <span><strong>Disable authenticator</strong><small>Remove app-based verification. Email OTP remains available.</small></span>
              <ChevronRight size={17} aria-hidden />
            </button>
          )}
          {removeUser && (
            <button type="button" className="iam-action iam-action-danger" onClick={removeUser}>
              <span><strong>Delete user permanently</strong><small>Remove the account, sessions and related records from the database.</small></span>
              <ChevronRight size={17} aria-hidden />
            </button>
          )}
        </section>
      )}
      <div className="iam-actions">
        <button type="button" onClick={history}>View login activity</button>
        {edit && (
          <button type="button" className="primary" onClick={edit}>
            Edit credentials
          </button>
        )}
      </div>
    </Panel>
  );
}

function memory(bytes: number | null) {
  return bytes == null
    ? 'Unavailable'
    : (bytes / 1048576).toLocaleString('en-IN', { maximumFractionDigits: 2 }) + ' MiB';
}

export function ResourceMonitor({ close }: { close: () => void }) {
  const [snapshot, setSnapshot] = useState<ResourceSnapshot>();
  const [mail, setMail] = useState<SecurityEmailUsageRecord | null>();
  const [error, setError] = useState(false);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setError(false);
    void securityRead('resources', signal)
      .then((data) => {
        if (!signal.aborted) setSnapshot(data);
      })
      .catch(() => {
        if (!signal.aborted) setError(true);
      });
    void fetchSecurityEmailUsage(signal)
      .then((data) => {
        if (!signal.aborted) setMail(data);
      })
      .catch(() => {
        if (!signal.aborted) setMail(null);
      });
    const timer = window.setInterval(() => {
      if (!document.hidden) setTick((t) => t + 1);
    }, 30000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [tick]);
  const s = snapshot;
  return (
    <Panel title="Resource monitoring" close={close}>
      <div className="iam-actions">
        <Activity size={18} />
        <p>Updates every 30 seconds while open</p>
        <button aria-label="Refresh resources" onClick={() => setTick((t) => t + 1)}>
          <RefreshCw size={16} />
        </button>
      </div>
      {error && <p role="alert">Runtime metrics unavailable. {s && 'Showing the last sample.'}</p>}
      {!s && !error && <p role="status">Reading service metrics…</p>}
      {s && (
        <>
          <h3>API worker</h3>
          <p>Sampled {stamp(s.sampled_at)} IST</p>
          <dl>
            <dt>Uptime</dt>
            <dd>
              {Math.floor(s.uptime_seconds / 3600)} h {Math.floor(s.uptime_seconds / 60) % 60} min{' '}
              {s.uptime_seconds % 60} s
            </dd>
            <dt>CPU time used</dt>
            <dd>{s.cpu_seconds} s since start</dd>
            <dt>Worker memory</dt>
            <dd>{memory(s.resident_bytes)}</dd>
            <dt>Container memory</dt>
            <dd>
              {memory(s.memory_bytes)}
              {s.memory_limit_bytes && ' of ' + memory(s.memory_limit_bytes)}
            </dd>
            <dt>Cached frames</dt>
            <dd>
              {s.cached_cameras} cameras · {memory(s.frame_bytes)}
            </dd>
          </dl>
          {s.memory_bytes != null && !!s.memory_limit_bytes && (
            <progress
              aria-label="Container memory usage"
              max={s.memory_limit_bytes}
              value={s.memory_bytes}
            />
          )}
          <h3>Database</h3>
          <dl>
            <dt>Engine</dt>
            <dd>{s.database}</dd>
            <dt>Session query</dt>
            <dd>{s.query_ms} ms</dd>
            <dt>Unexpired sessions</dt>
            <dd>{s.unexpired_sessions}</dd>
          </dl>
        </>
      )}
      <h3>Daily email quota · UTC</h3>
      {mail ? (
        <>
          <p>
            {mail.used_today} of {mail.daily_limit} emails used · {mail.remaining_today} remaining
          </p>
          <progress aria-label="Email usage" value={mail.used_today} max={mail.daily_limit} />
          <dl>
            {Object.entries(mail.breakdown).map(([key, n]) => (
              <div key={key} style={{ display: 'contents' }}>
                <dt>{label(key)}</dt>
                <dd>{n}</dd>
              </div>
            ))}
          </dl>
        </>
      ) : (
        <p>{mail === null ? 'Quota unavailable' : 'Checking quota…'}</p>
      )}
    </Panel>
  );
}

export function Pager({
  page,
  size,
  more,
  count,
  change,
}: {
  page: number;
  size: number;
  more: boolean;
  count: number;
  change: (page: number, size: number) => void;
}) {
  return (
    <div className="iam-pager">
      <label>
        Rows per page{' '}
        <select value={size} onChange={(e) => change(0, Number(e.target.value))}>
          {[10, 25, 50].map((n) => (
            <option key={n}>{n}</option>
          ))}
        </select>
      </label>
      <span>
        {count ? `${page * size + 1}–${page * size + count}` : '0 results'} · Page {page + 1}
      </span>
      <button disabled={!page} onClick={() => change(page - 1, size)}>
        <ChevronLeft size={16} />
        Previous
      </button>
      <button disabled={!more} onClick={() => change(page + 1, size)}>
        Next
        <ChevronRight size={16} />
      </button>
    </div>
  );
}

const assessments: Record<string, string> = {
  none: 'Unclassified',
  suspected: 'Suspected false negative',
  confirmed_fn: 'Confirmed false negative',
  confirmed_malicious: 'Confirmed malicious',
  benign: 'Benign',
};
const blank = { search: '', stage: '', outcome: '', assessment: '', since: '', until: '' };
export function EventHistory({
  audit,
  account,
  clearAccount,
  revision,
  review,
}: {
  audit: boolean;
  account?: SecurityUserRecord;
  clearAccount: () => void;
  revision: number;
  review: (event: LoginAttemptRecord) => void;
}) {
  const [filters, setFilters] = useState(blank);
  const [page, setPage] = useState(0);
  const [size, setSize] = useState(10);
  const [rows, setRows] = useState<(SecurityAuditLogRecord | LoginAttemptRecord)[]>([]);
  const [detail, setDetail] = useState<SecurityAuditLogRecord>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const update = (patch: Partial<typeof blank>) => {
    setPage(0);
    setFilters((old) => ({ ...old, ...patch }));
  };
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    const timer = window.setTimeout(
      async () => {
        try {
          const params = new URLSearchParams({ limit: String(size + 1), offset: String(page * size) });
          if (filters.since && filters.until && filters.since > filters.until)
            throw new Error('Choose an end date on or after the start date.');
          if (account) params.set('account_id', account.id);
          for (const [key, value] of Object.entries(filters)) {
            if (!value.trim()) continue;
            if (key === 'since' || key === 'until') {
              const start = Date.parse(value + 'T00:00:00+05:30');
              params.set(key, new Date(start + (key === 'until' ? 86400000 : 0)).toISOString());
            } else if (key === 'assessment' && value === 'flagged')
              params.set('malicious_only', 'true');
            else params.set(key, value.trim());
          }
          const records = await securityRead(
            audit ? 'audit-logs' : 'attempts',
            controller.signal,
            params,
          );
          if (account && records.some((row) => !('user_id' in row) || row.user_id !== account.id)) {
            throw new Error('The server could not filter by account. Refresh after the API update.');
          }
          if (!controller.signal.aborted) setRows(records);
        } catch (err) {
          if (!controller.signal.aborted)
            setError(err instanceof Error ? err.message : 'Unable to load events.');
        } finally {
          if (!controller.signal.aborted) setLoading(false);
        }
      },
      filters.search ? 250 : 0,
    );
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [account, audit, filters, page, revision, size]);
  return (
    <section className="iam-history">
      <div className="iam-filters">
        <label className="grow">
          {audit ? 'Actor, event or resource' : 'Username or IP address'}
          <input
            type="search"
            maxLength={128}
            value={filters.search}
            onChange={(e) => update({ search: e.target.value })}
            placeholder="Search records"
          />
        </label>
        {!audit && (
          <>
            <label>
              Outcome
              <select value={filters.outcome} onChange={(e) => update({ outcome: e.target.value })}>
                <option value="">All outcomes</option>
                <option value="success">Success</option>
                <option value="failed">Failed</option>
                <option value="blocked">Blocked</option>
              </select>
            </label>
            <label>
              Stage
              <select value={filters.stage} onChange={(e) => update({ stage: e.target.value })}>
                <option value="">All stages</option>
                <option value="credentials">Credentials</option>
                <option value="otp">OTP</option>
                <option value="trusted_device">Trusted device</option>
                <option value="password_reset">Password reset</option>
              </select>
            </label>
            <label>
              Assessment
              <select
                value={filters.assessment}
                onChange={(e) => update({ assessment: e.target.value })}
              >
                <option value="">All assessments</option>
                <option value="flagged">Flagged malicious</option>
                {Object.entries(assessments).map(([value, name]) => (
                  <option key={value} value={value}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              From (IST)
              <input
                type="date"
                value={filters.since}
                onChange={(e) => update({ since: e.target.value })}
              />
            </label>
            <label>
              Through (IST)
              <input
                type="date"
                value={filters.until}
                onChange={(e) => update({ until: e.target.value })}
              />
            </label>
          </>
        )}
        <button
          onClick={() => {
            update(blank);
            clearAccount();
          }}
        >
          Clear filters
        </button>
      </div>
      {account && (
        <button
          className="iam-account"
          onClick={() => {
            setPage(0);
            clearAccount();
          }}
        >
          Account · {account.username} <X size={15} />
        </button>
      )}
      {loading ? (
        <p role="status">Loading records…</p>
      ) : error ? (
        <p role="alert">{error}</p>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table>
              <thead>
                <tr>
                  {(audit
                    ? ['Time (IST)', 'Actor', 'Event', 'Resource', 'Outcome', 'Details']
                    : ['Time (IST)', 'Account', 'IP address', 'Outcome', 'Assessment', 'Action']
                  ).map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.slice(0, size).map((row) => (
                  <tr key={row.id}>
                    <td>{stamp(row.created_at)}</td>
                    {'actor_sub' in row ? (
                      <>
                        <td>
                          {row.actor_sub}
                          <small>{label(row.actor_role)}</small>
                        </td>
                        <td>{label(row.action)}</td>
                        <td>
                          {label(row.resource_type)}
                          <small>{row.resource_id}</small>
                        </td>
                        <td>{label(row.outcome)}</td>
                        <td>
                          <button onClick={() => setDetail(row)}>Inspect</button>
                        </td>
                      </>
                    ) : (
                      <>
                        <td>
                          {row.username}
                          <small>{row.stage === 'otp' ? 'OTP' : label(row.stage)}</small>
                        </td>
                        <td>{row.ip_address}</td>
                        <td>
                          {label(row.outcome)}
                          {row.failure_reason && (
                            <small>{label(row.failure_reason.toLowerCase())}</small>
                          )}
                        </td>
                        <td>
                          {row.is_malicious && <strong>Malicious · </strong>}
                          {assessments[row.false_negative_status] || 'Unclassified'}
                          {row.reviewed_by && <small>Reviewed by {row.reviewed_by}</small>}
                        </td>
                        <td>
                          <button onClick={() => review(row)}>Review</button>
                        </td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!rows.length && <p>No matching records.</p>}
          <Pager
            page={page}
            size={size}
            count={Math.min(rows.length, size)}
            more={rows.length > size}
            change={(p, n) => {
              setPage(p);
              setSize(n);
            }}
          />
        </>
      )}
      {detail && (
        <Panel title={'Audit event #' + detail.id} close={() => setDetail(undefined)}>
          <h3>{detail.action}</h3>
          <p>
            {stamp(detail.created_at)} IST · {detail.actor_sub}
          </p>
          <dl>
            <dt>Outcome</dt>
            <dd>{detail.outcome}</dd>
            <dt>Resource</dt>
            <dd>
              {detail.resource_type} · {detail.resource_id}
            </dd>
          </dl>
          <pre>{JSON.stringify(detail.details_json, null, 2)}</pre>
        </Panel>
      )}
    </section>
  );
}
