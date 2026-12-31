import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  ArrowLeft,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  Inbox,
  Mail,
  Plus,
  RefreshCw,
  Search,
  Send,
  X,
} from 'lucide-react';
import {
  createAdminComplaint,
  fetchComplaintPage,
  type ComplaintPage,
  replyToAdminComplaint,
  updateSecurityComplaintStatus,
  type AdminComplaintRecord as Ticket,
  type ComplaintStatus,
  type ComplaintSeverity,
} from '../services/securityApi';
import './complaints.css';

const statuses: Record<string, string> = {
  received: 'Received',
  under_progress: 'In progress',
  details_requested: 'Details requested',
  resolved: 'Resolved',
};
const priority = ['critical', 'high', 'medium', 'low'];
const categories = [
  'Access & Permissions',
  'Security Concern',
  'AI / CV Issue',
  'System Bug',
  'Camera & Evidence',
  'Other',
];
const portals: Record<string, string> = {
  'command-center': 'Command Centre',
  'ai-portal': 'AI Investigation',
  'security-auditor': 'Security Auditor',
};
const mailStates = {
  sent: 'Email sent',
  sending: 'Sending email',
  unknown: 'Email delivery unconfirmed',
  queued: 'Email queued',
  retrying: 'Email retry pending',
  failed: 'Email delivery failed',
};
const format = new Intl.DateTimeFormat('en-IN', {
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
  timeZone: 'Asia/Kolkata',
});
function date(value: string) {
  return format.format(new Date(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z')) + ' IST';
}
function errorText(err: unknown) {
  return err instanceof Error ? err.message : 'Could not complete this request. Please try again.';
}
function Status({ value }: { value: string }) {
  return <span className={'case-status ' + value}>{statuses[value] ?? value}</span>;
}

function NewComplaint({
  source,
  close,
  save,
}: {
  source: string;
  close: () => void;
  save: (ticket: Ticket) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [description, setDescription] = useState('');
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const data = new FormData(e.currentTarget);
    const field = (key: string) => String(data.get(key) ?? '').trim();
    if (field('subject').length < 3 || description.trim().length < 5) {
      setError('Enter a subject of at least 3 characters and a description of at least 5 characters.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      save(
        await createAdminComplaint({
          source_portal: source,
          category: field('category'),
          severity: field('severity') as ComplaintSeverity,
          subject: field('subject'),
          description: description.trim(),
          reference_id: field('reference') || null,
        }),
      );
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }
  return (
    <dialog
      className="case-dialog"
      ref={dialog}
      aria-labelledby="case-form-title"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
    >
      <form onSubmit={submit}>
        <div className="case-line">
          <div>
            <h2 id="case-form-title">New complaint</h2>
            <p>{portals[source]} · Sent to the Security Auditor</p>
          </div>
          <button type="button" aria-label="Close form" onClick={close} disabled={busy}>
            <X size={17} />
          </button>
        </div>
        <div className="case-fields">
          <label>
            Category
            <select name="category">
              {categories.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </label>
          <label>
            Priority
            <select name="severity" defaultValue="medium">
              <option value="low">Low · Minor inconvenience</option>
              <option value="medium">Medium · Work affected</option>
              <option value="high">High · Work blocked</option>
              <option value="critical">Critical · Immediate risk</option>
            </select>
          </label>
        </div>
        <label>
          Subject
          <input
            name="subject"
            required
            minLength={3}
            maxLength={160}
            placeholder="Briefly describe the issue"
          />
        </label>
        <label>
          Incident or camera ID (optional)
          <input name="reference" maxLength={128} placeholder="Reference related to this complaint" />
        </label>
        <label>
          Description
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            required
            rows={5}
            minLength={5}
            maxLength={4000}
            placeholder="What happened, when did it happen and how did it affect your work?"
          />
        </label>
        <div className="case-line">
          <small>Do not include passwords, OTPs or access tokens.</small>
          <small>{description.length}/4000</small>
        </div>
        <p className="case-callout">
          <Mail size={17} /> Your complaint number and status updates will go to your registered email
          address.
        </p>
        {error && <p role="alert">{error}</p>}
        <div className="case-buttons">
          <button type="button" disabled={busy} onClick={close}>
            Cancel
          </button>
          <button className="case-primary" disabled={busy}>
            <Send size={16} />
            {busy ? 'Submitting…' : 'Submit complaint'}
          </button>
        </div>
      </form>
    </dialog>
  );
}

type Draft = { stage: string; message: string; version: string };

function TicketDetails({
  draft,
  changeDraft,
  ticket: t,
  auditor,
  save,
  back,
}: {
  draft?: Draft;
  changeDraft: (draft: Draft | undefined) => void;
  ticket: Ticket;
  auditor: boolean;
  save: (ticket: Ticket) => void;
  back: () => void;
}) {
  const { stage, message, version } = draft ?? { stage: t.status, message: '', version: t.updated_at };
  function edit(next: Partial<Draft>) {
    const value = { stage, message, version, ...next };
    changeDraft(value.message || value.stage !== t.status ? value : undefined);
  }
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const dirty = !!message.trim() || stage !== t.status;
  const requiresNote =
    !auditor || stage === 'resolved' || stage === 'details_requested' || stage === t.status;
  const replyNeeded = t.status === 'details_requested' && !auditor;
  const locked = !auditor && t.status === 'resolved';
  const noteLabel = !auditor
    ? 'Reply to the auditor'
    : stage === 'resolved'
      ? 'Resolution summary'
      : stage === 'details_requested'
        ? 'What information is needed?'
        : 'Message to the filer';
  const latest = t.updates[t.updates.length - 1];
  const mail = [...t.updates].reverse().find((u) => u.email_status)?.email_status;
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    if (requiresNote && message.trim().length < 2) {
      setError('Please enter a message of at least two characters.');
      return;
    }
    setError('');
    setBusy(true);
    try {
      const next = auditor
        ? await updateSecurityComplaintStatus(t.complaint_id, stage as ComplaintStatus, version, message)
        : await replyToAdminComplaint(t.complaint_id, message.trim());
      changeDraft(undefined);
      save(next);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  function receipt() {
    const text = [
      'DRISHTI · Complaint receipt',
      t.complaint_id,
      'Subject: ' + t.subject,
      'Registered: ' + date(t.created_at),
      'Status: ' + statuses[t.status],
      'Last update: ' + date(t.updated_at),
      'Source: ' + (portals[t.source_portal] ?? t.source_portal),
      'Category: ' + t.category,
      'Priority: ' + t.severity,
    ].join('\n');
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = t.complaint_id + '.txt';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <article className="case-detail">
      <button className="case-back" onClick={back}>
        <ArrowLeft size={16} />
        All complaints
      </button>
      <div className="case-line">
        <div className="case-buttons">
          <button
            aria-label="Copy complaint number"
            title="Copy complaint number"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(t.complaint_id);
                setCopied(true);
              } catch {
                setError('Select the complaint number to copy it manually.');
              }
            }}
          >
            {t.complaint_id}
            {copied ? <Check size={15} /> : <Copy size={15} />}
          </button>
          <Status value={t.status} />
        </div>
        <button onClick={receipt}>
          <Download size={16} />
          Receipt
        </button>
      </div>
      <h2>{t.subject}</h2>
      <div className="case-meta">
        <span>{portals[t.source_portal] ?? t.source_portal}</span>
        <span>{t.category}</span>
        <span className="case-priority">{t.severity} priority</span>
        {t.reference_id && <span>Ref. {t.reference_id}</span>}
      </div>
      {auditor && (
        <p>
          Filed by <strong>{t.reporter_username}</strong> · {t.reporter_email}
        </p>
      )}
      <p className="case-text">{t.description}</p>
      <div className="case-line">
        <small>Registered {date(t.created_at)}</small>
        {mail && (
          <small className="case-mail">
            <Mail size={15} />
            {mailStates[mail]}
          </small>
        )}
      </div>
      {replyNeeded && (
        <div className="case-callout">
          <div>
            <strong>Information needed</strong>
            <p className="case-text">{t.auditor_note || latest?.message}</p>
          </div>
        </div>
      )}
      {locked && (
        <div className="case-callout">
          <div>
            <strong>Resolution · {date(t.resolved_at || t.updated_at)}</strong>
            <p className="case-text">{t.auditor_note || latest?.message}</p>
          </div>
        </div>
      )}
      {!locked && (
        <form onSubmit={submit} className="case-compose" data-dirty={dirty || busy}>
          {auditor && (
            <label>
              Status
              <select disabled={busy} value={stage} onChange={(e) => edit({ stage: e.target.value })}>
                {Object.entries(statuses).map(([id, name]) => (
                  <option value={id} key={id}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            {noteLabel}
            {!requiresNote ? ' (optional)' : ''}
            <textarea
              disabled={busy}
              rows={3}
              required={requiresNote}
              maxLength={2000}
              value={message}
              placeholder={
                auditor
                  ? 'Visible to the person who filed this complaint'
                  : 'Share additional details with the Security Auditor'
              }
              onChange={(e) => edit({ message: e.target.value })}
            />
          </label>
          <div className="case-line">
            <small>
              {auditor && stage !== t.status
                ? 'An email will be queued for this status change.'
                : replyNeeded
                  ? 'Your reply will return this case to review.'
                  : message.length + '/2000 characters'}
            </small>
            <button className="case-primary" disabled={busy || !dirty || version !== t.updated_at}>
              <Send size={15} />
              {busy ? 'Saving…' : auditor ? 'Save update' : 'Send reply'}
            </button>
          </div>
          {version !== t.updated_at && (
            <p role="alert">
              This complaint has changed. Review the latest activity before submitting your draft.
            </p>
          )}
          {version !== t.updated_at && (
            <button
              type="button"
              onClick={() => {
                edit({ version: t.updated_at });
                setError('');
              }}
            >
              Review complete · Use latest version
            </button>
          )}
        </form>
      )}
      {error && <p role="alert">{error}</p>}
      <h3>Activity history</h3>
      <ol className="case-history">
        {[...t.updates].reverse().map((u) => (
          <li key={u.id}>
            <div className="case-line">
              <strong>
                {statuses[u.status] ?? u.status} ·{' '}
                {u.actor_sub === t.reporter_username ? (auditor ? 'Filer' : 'You') : 'Security Auditor'}
              </strong>
              <small>{date(u.created_at)}</small>
            </div>
            <p className="case-text">{u.message}</p>
            {u.email_status && <small>{mailStates[u.email_status]}</small>}
          </li>
        ))}
      </ol>
    </article>
  );
}

type Props =
  | { sourcePortal: 'command-center' | 'ai-portal'; revision?: never }
  | { sourcePortal?: never; revision: number };
export default function ComplaintDesk({ sourcePortal, revision }: Props) {
  const auditor = !sourcePortal;
  const [result, setResult] = useState<ComplaintPage>();
  // Keep sensitive drafts in this mounted desk only. Never persist them in browser storage.
  const [drafts, setDrafts] = useState<Record<string, Draft | undefined>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [creating, setCreating] = useState(false);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('');
  const [severity, setSeverity] = useState('');
  const [sort, setSort] = useState('updated');
  const [selected, setSelected] = useState('');
  const [page, setPage] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [mobileDetail, setMobileDetail] = useState(false);
  const desk = useRef<HTMLDivElement>(null);
  const perPage = 8;
  const ticket = result?.detail;
  const visible = result?.rows ?? [];
  const matches = result?.matches ?? 0;
  const total = result?.total ?? 0;
  const limit = result?.max_active;
  const active = total - (result?.counts.resolved ?? 0);
  const current = (result?.offset ?? 0) / perPage;
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(''), 6000);
    return () => clearTimeout(timer);
  }, [notice]);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const params = new URLSearchParams({
      limit: String(perPage),
      offset: String(page * perPage),
      search: query.trim(),
      status: filter,
      priority: severity,
      sort,
      selected,
    });
    let timer: number;
    let pending = false;
    let lastRead = 0;
    async function load(background = false) {
      if (signal.aborted || pending) return;
      if (
        background &&
        (document.hidden || desk.current?.querySelector('.case-compose[data-dirty="true"],dialog[open]'))
      )
        return;
      if (!background) setLoading(true);
      pending = true;
      window.clearTimeout(timer);
      try {
        const data = await fetchComplaintPage(auditor, params, signal);
        if (signal.aborted) return;
        lastRead = Date.now();
        setResult(data);
        setError('');
        // Refresh pending delivery status only. Idle desks refresh on focus or request.
        if (
          data.detail?.updates.some((u) =>
            ['queued', 'retrying', 'sending'].includes(u.email_status ?? ''),
          )
        ) {
          timer = window.setTimeout(() => void load(true), 30000);
        }
      } catch (err) {
        if (!signal.aborted) {
          if (!background) setResult(undefined);
          setError(errorText(err));
        }
      } finally {
        pending = false;
        if (!signal.aborted) setLoading(false);
      }
    }
    const onFocus = () => {
      if (Date.now() - lastRead >= 60000) void load(true);
    };
    timer = window.setTimeout(() => void load(), query ? 250 : 0);
    window.addEventListener('focus', onFocus);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      window.removeEventListener('focus', onFocus);
    };
  }, [auditor, revision, refresh, query, filter, severity, sort, selected, page]);
  const reset = () => {
    setQuery('');
    setFilter('');
    setSeverity('');
    setPage(0);
    setSort('updated');
  };
  function save(t: Ticket) {
    const wasNew = creating;
    setCreating(false);
    reset();
    setSelected(t.id);
    setMobileDetail(true);
    setResult((old) => old && { ...old, detail: t });
    setNotice((wasNew ? 'Complaint registered' : 'Update saved') + ' · ' + t.complaint_id);
    setRefresh((n) => n + 1);
  }
  return (
    <div ref={desk} className={'case-desk' + (mobileDetail && ticket ? ' detail-open' : '')}>
      {!auditor && (
        <div className="case-line case-title">
          <div>
            <h1>My complaints</h1>
            <p>Contact the Security Auditor and track your requests across portals.</p>
          </div>
          <div className="case-buttons">
            <button
              onClick={() => {
                setNotice('');
                setLoading(true);
                setRefresh((n) => n + 1);
              }}
              disabled={loading}
            >
              <RefreshCw size={16} />
              Refresh
            </button>
            <button
              className="case-primary"
              disabled={loading || limit == null || active >= limit}
              onClick={() => setCreating(true)}
            >
              <Plus size={17} />
              New complaint
            </button>
          </div>
        </div>
      )}
      {sourcePortal && creating && (
        <NewComplaint source={sourcePortal} close={() => setCreating(false)} save={save} />
      )}
      {notice && (
        <div role="status" className="case-line case-notice">
          {notice}
          <button aria-label="Dismiss confirmation" onClick={() => setNotice('')}>
            <X size={15} />
          </button>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      {limit != null && (
        <p className="case-quota">
          {active} of {limit} active complaints
          {active >= limit ? ' · A new complaint can be filed when one is resolved.' : ''}
        </p>
      )}
      <div className="case-grid">
        <section className="case-queue">
          <div className="case-tools">
            <div className="case-line">
              <h2>{auditor ? 'Complaint queue' : 'My requests'}</h2>
              <small role="status">{loading ? 'Loading…' : `${matches} of ${total}`}</small>
            </div>
            <div className="case-search">
              <Search size={16} />
              <input
                aria-label="Search complaints"
                maxLength={256}
                type="search"
                value={query}
                placeholder={
                  auditor ? 'Number, subject, reference or filer' : 'Number, subject or reference'
                }
                onChange={(e) => {
                  setQuery(e.target.value);
                  setPage(0);
                }}
              />
            </div>
            <div className="case-fields">
              <select
                aria-label="Filter by complaint status"
                value={filter}
                onChange={(e) => {
                  setFilter(e.target.value);
                  setPage(0);
                }}
              >
                <option value="">All statuses</option>
                {Object.entries(statuses).map(([id, name]) => (
                  <option value={id} key={id}>
                    {name} ({result?.counts[id] ?? 0})
                  </option>
                ))}
              </select>
              <select
                aria-label="Filter by priority"
                value={severity}
                onChange={(e) => {
                  setSeverity(e.target.value);
                  setPage(0);
                }}
              >
                <option value="">All priorities</option>
                {priority.map((p) => (
                  <option key={p} value={p}>
                    {p[0].toUpperCase() + p.slice(1)}
                  </option>
                ))}
              </select>
            </div>
            <div className="case-line">
              <select
                aria-label="Sort complaints"
                value={sort}
                onChange={(e) => {
                  setSort(e.target.value);
                  setPage(0);
                }}
              >
                <option value="updated">Recently updated</option>
                <option value="priority">Highest priority</option>
                <option value="oldest">Oldest first</option>
              </select>
              <button onClick={reset}>Reset</button>
            </div>
          </div>
          {visible.map((t) => (
            <button
              key={t.id}
              disabled={loading}
              aria-pressed={ticket?.id === t.id}
              className="case-row"
              onClick={() => {
                if (t.id !== ticket?.id) {
                  setLoading(true);
                  setResult((old) => old && { ...old, detail: null });
                  if (t.id === selected) setRefresh((n) => n + 1);
                  else setSelected(t.id);
                }
                setMobileDetail(true);
                setNotice('');
              }}
            >
              <div className="case-line">
                <small>{t.complaint_id}</small>
                <Status value={t.status} />
              </div>
              <strong>{t.subject}</strong>
              {drafts[t.id] && <small>Unsaved draft</small>}
              <div className="case-line">
                <small className={'case-priority ' + t.severity}>{t.severity}</small>
                <small>{date(t.updated_at)}</small>
              </div>
            </button>
          ))}
          {!visible.length && (
            <p className="case-empty">
              {loading
                ? 'Loading complaints…'
                : error
                  ? 'Could not load records.'
                  : total
                    ? 'No matches. Try clearing the filters.'
                    : 'No complaints yet.'}
            </p>
          )}
          {matches > perPage && (
            <div className="case-line case-pages">
              <button disabled={!current} onClick={() => setPage(current - 1)}>
                <ChevronLeft size={16} />
                Previous
              </button>
              <small>
                {current + 1} / {Math.ceil(matches / perPage)}
              </small>
              <button disabled={(current + 1) * perPage >= matches} onClick={() => setPage(current + 1)}>
                Next
                <ChevronRight size={16} />
              </button>
            </div>
          )}
        </section>
        {ticket ? (
          <TicketDetails
            key={ticket.id}
            draft={drafts[ticket.id]}
            changeDraft={(draft) => setDrafts((previous) => ({ ...previous, [ticket.id]: draft }))}
            ticket={ticket}
            save={save}
            auditor={auditor}
            back={() => setMobileDetail(false)}
          />
        ) : (
          <section className="case-empty">
            <Inbox size={29} />
            <h2>
              {loading
                ? 'Loading…'
                : error
                  ? 'Complaint unavailable'
                  : total
                    ? 'No matching complaints'
                    : 'No complaints to display'}
            </h2>
            {!auditor && !total && !loading && !error && (
              <p>Use New complaint to report a problem. You’ll receive a tracking number by email.</p>
            )}
          </section>
        )}
      </div>
    </div>
  );
}
