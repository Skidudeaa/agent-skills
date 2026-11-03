// Reference companion surface: kernel anatomy (ConversationShell, Rail, Inset)
// with @dark-roast/companion-ui presentation inside it. Every stand-in is
// marked REPLACE; the anatomy, truth attributes, and resolution rules stay.
//
// Grammar exercised here (see the skill's SKILL.md):
//   context flows toward one conversation, admission is explicit and reversible,
//   "new chat with X" and "add X to chat" are separate actions, generated
//   changes are proposals with per-hunk and whole-card resolution, streaming is
//   calm and stoppable, and a stopped reply stays as partial evidence.

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ConversationShell, Inset, Rail, Stack } from 'dark-roast-theme/react';
import type { OiActivity, OiFreshness, OiSeverity } from 'dark-roast-theme/react';
import {
  ComposerFrame,
  ContextInspector,
  ProposalCard,
  ResponseCard,
  ReviewButton,
  RichText,
  type ContextSource,
} from '@dark-roast/companion-ui';

type Resolution = 'pending' | 'accepted' | 'rejected';

interface Hunk {
  readonly id: string;
  readonly file: string;
  readonly removed: readonly string[];
  readonly added: readonly string[];
  readonly resolution: Resolution;
}

type Turn =
  | { readonly id: number; readonly kind: 'entered'; readonly text: string }
  | { readonly id: number; readonly kind: 'generated'; readonly text: string; readonly streaming: boolean; readonly stopped: boolean }
  | { readonly id: number; readonly kind: 'proposal'; readonly summary: string; readonly hunks: readonly Hunk[] };

interface Source {
  readonly id: string;
  readonly label: string;
  readonly description: string;
  readonly admitted: boolean;
}

// REPLACE: your real context sources (selection, terminal output, files, search results).
const SOURCES: readonly Source[] = [
  { id: 'readme', label: 'README.md', description: 'Project overview', admitted: true },
  { id: 'server', label: 'src/server.ts', description: 'Referenced in the last reply', admitted: false },
  { id: 'terminal', label: 'Terminal: npm test', description: '2 failures, 41 passed', admitted: false },
];

// REPLACE: your transport. This canned reply streams in chunks to show the live state.
const CANNED_REPLY = [
  'The failing tests share one cause: `parsePort` returns a string when `PORT` is set.',
  '',
  '```ts',
  'export function parsePort(value: string | undefined): number {',
  '  const port = Number(value ?? 8080);',
  '  if (!Number.isInteger(port)) throw new Error(`invalid PORT: ${value}`);',
  '  return port;',
  '}',
  '```',
  '',
  'I have proposed the change below. Accept or reject each hunk.',
].join('\n');

const PROPOSED_HUNKS: readonly Omit<Hunk, 'resolution'>[] = [
  {
    id: 'h1',
    file: 'src/config.ts',
    removed: ['  return value ?? "8080";'],
    added: ['  const port = Number(value ?? 8080);', '  if (!Number.isInteger(port)) throw new Error(`invalid PORT: ${value}`);', '  return port;'],
  },
  {
    id: 'h2',
    file: 'src/server.ts',
    removed: ['app.listen(parseInt(parsePort(env.PORT)));'],
    added: ['app.listen(parsePort(env.PORT));'],
  },
];

interface ShellState {
  readonly activity: OiActivity;
  readonly severity: OiSeverity;
  readonly freshness: OiFreshness;
  readonly status: string;
  readonly detail: string;
}

const READY: ShellState = { activity: 'ready', severity: 'neutral', freshness: 'recent', status: 'Connected', detail: 'Conversation is up to date.' };
const LIVE: ShellState = { activity: 'live', severity: 'positive', freshness: 'live', status: 'Reply in progress', detail: 'Text is arriving. Esc stops it; what arrived is kept.' };

/** Certainty of a proposal card: open while any hunk is pending, then settled by the user's decisions. */
function proposalCertainty(hunks: readonly Hunk[]): 'inferred' | 'confirmed' | 'disputed' {
  if (hunks.some((hunk) => hunk.resolution === 'pending')) return 'inferred';
  return hunks.some((hunk) => hunk.resolution === 'accepted') ? 'confirmed' : 'disputed';
}

const HUNK_CERTAINTY = { pending: 'inferred', accepted: 'confirmed', rejected: 'disputed' } as const;

export function App() {
  const [turns, setTurns] = useState<readonly Turn[]>([]);
  const [sources, setSources] = useState<readonly Source[]>(SOURCES);
  const [shell, setShell] = useState<ShellState>(READY);
  const [draft, setDraft] = useState('');
  const nextId = useRef(1);
  const stream = useRef<number | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const live = shell.activity === 'live';

  // Development only: the kernel's checker judges the live DOM after every render.
  useEffect(() => {
    if (!import.meta.env?.DEV || !rootRef.current) return;
    void import('dark-roast-theme/system/conformance').then(({ checkConformance, formatFindings, fromDom }) => {
      if (!rootRef.current) return;
      const findings = formatFindings(checkConformance(fromDom(rootRef.current)).findings);
      if (findings.length) console.error('[oi] conformance findings:\n' + findings.join('\n'));
    });
  });

  useEffect(() => () => { if (stream.current !== null) window.clearInterval(stream.current); }, []);

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || live) return;
    const replyId = nextId.current + 1;
    nextId.current += 2;
    setTurns((current) => [
      ...current,
      { id: replyId - 1, kind: 'entered', text },
      { id: replyId, kind: 'generated', text: '', streaming: true, stopped: false },
    ]);
    setDraft('');
    setShell(LIVE);

    let offset = 0;
    stream.current = window.setInterval(() => {
      offset = Math.min(CANNED_REPLY.length, offset + 12);
      const done = offset === CANNED_REPLY.length;
      setTurns((current) =>
        current.map((turn) =>
          turn.id === replyId && turn.kind === 'generated' ? { ...turn, text: CANNED_REPLY.slice(0, offset), streaming: !done } : turn,
        ),
      );
      if (!done) return;
      window.clearInterval(stream.current ?? undefined);
      stream.current = null;
      const proposalId = nextId.current++;
      setTurns((current) => [
        ...current,
        { id: proposalId, kind: 'proposal', summary: 'Parse PORT as a number', hunks: PROPOSED_HUNKS.map((hunk) => ({ ...hunk, resolution: 'pending' })) },
      ]);
      setShell(READY);
    }, 40);
  }

  // Cancellation settles the live region: the partial reply stays, marked partial.
  function stop() {
    if (stream.current === null) return;
    window.clearInterval(stream.current);
    stream.current = null;
    setTurns((current) => current.map((turn) => (turn.kind === 'generated' && turn.streaming ? { ...turn, streaming: false, stopped: true } : turn)));
    setShell({ ...READY, severity: 'warning', status: 'Reply stopped', detail: 'The partial reply is kept below.' });
  }

  // REPLACE: apply or discard against the real file, after revalidating its base revision.
  function resolve(turnId: number, hunkId: string | null, resolution: Exclude<Resolution, 'pending'>) {
    setTurns((current) =>
      current.map((turn) =>
        turn.id === turnId && turn.kind === 'proposal'
          ? {
              ...turn,
              hunks: turn.hunks.map((hunk) =>
                hunk.resolution === 'pending' && (hunkId === null || hunk.id === hunkId) ? { ...hunk, resolution } : hunk,
              ),
            }
          : turn,
      ),
    );
  }

  function admit(id: string, admitted: boolean) {
    setSources((current) => current.map((source) => (source.id === id ? { ...source, admitted } : source)));
  }

  // "New chat with X" is a different intent from "add X": it starts fresh.
  function newChatWith(id: string) {
    stop();
    setTurns([]);
    setSources((current) => current.map((source) => ({ ...source, admitted: source.id === id })));
    setShell(READY);
  }

  const admitted: ContextSource[] = sources
    .filter((source) => source.admitted)
    .map((source) => ({
      id: source.id,
      label: source.label,
      description: source.description,
      actions: <button type="button" className="app-link-button" onClick={() => admit(source.id, false)}>Remove from chat</button>,
    }));
  const suggested: ContextSource[] = sources
    .filter((source) => !source.admitted)
    .map((source) => ({
      id: source.id,
      label: source.label,
      description: source.description,
      actions: (
        <>
          <button type="button" className="app-link-button" onClick={() => admit(source.id, true)}>Add to chat</button>
          <button type="button" className="app-link-button" onClick={() => newChatWith(source.id)}>New chat with this</button>
        </>
      ),
    }));

  return (
    <Stack as="main" className="starter-page">
      <header className="starter-masthead">
        <h1 id="app-title" className="starter-title">Companion</h1>
      </header>

      <Rail ref={rootRef} className="app-rail">
        <Rail.Content>
          <ConversationShell
            aria-labelledby="app-title"
            className="starter-shell"
            surface="raised"
            density="standard"
            activity={shell.activity}
            severity={shell.severity}
            freshness={shell.freshness}
            completeness={turns.length ? 'complete' : 'missing'}
            turns={
              <Inset className="starter-turns" role="region" tabIndex={0} aria-label="Conversation turns">
                {turns.length === 0 ? <p className="app-empty">Ask a question, or add context from the rail first.</p> : null}
                {turns.map((turn) => {
                  if (turn.kind === 'entered') {
                    return (
                      <article key={turn.id} className="starter-turn" data-oi-source="user-entered">
                        <p>{turn.text}</p>
                      </article>
                    );
                  }
                  if (turn.kind === 'generated') {
                    return (
                      <ResponseCard
                        key={turn.id}
                        streaming={turn.streaming}
                        data-oi-source="generated"
                        data-oi-certainty="uncertain"
                        data-oi-completeness={turn.stopped ? 'partial' : turn.streaming ? undefined : 'complete'}
                      >
                        <RichText text={turn.text || ' '} onUseContext={(code, language) => setDraft((d) => `${d}\n\`\`\`${language}\n${code}\n\`\`\``.trimStart())} />
                        {turn.stopped ? <p className="app-turn-meta">Stopped. Partial reply kept.</p> : null}
                      </ResponseCard>
                    );
                  }
                  const open = turn.hunks.some((hunk) => hunk.resolution === 'pending');
                  return (
                    <ProposalCard
                      key={turn.id}
                      status={open ? 'pending' : proposalCertainty(turn.hunks) === 'confirmed' ? 'accepted' : 'rejected'}
                      data-oi-source="generated"
                      data-oi-certainty={proposalCertainty(turn.hunks)}
                    >
                      <h2 className="app-proposal-title">{turn.summary}</h2>
                      {turn.hunks.map((hunk) => (
                        <section key={hunk.id} className="app-hunk" data-oi-source="generated" data-oi-certainty={HUNK_CERTAINTY[hunk.resolution]} aria-label={`Change to ${hunk.file}`}>
                          <p className="app-hunk-file">{hunk.file}</p>
                          <pre className="app-diff" role="region" tabIndex={0} aria-label={`Diff for ${hunk.file}`}>
                            {hunk.removed.map((line, index) => <span key={`r${index}`} className="app-diff-removed">{`- ${line}\n`}</span>)}
                            {hunk.added.map((line, index) => <span key={`a${index}`} className="app-diff-added">{`+ ${line}\n`}</span>)}
                          </pre>
                          {hunk.resolution === 'pending' ? (
                            <div className="starter-turn-actions">
                              <ReviewButton intent="accept" aria-label={`Accept change to ${hunk.file}`} onClick={() => resolve(turn.id, hunk.id, 'accepted')}>Accept</ReviewButton>
                              <ReviewButton intent="reject" aria-label={`Reject change to ${hunk.file}`} onClick={() => resolve(turn.id, hunk.id, 'rejected')}>Reject</ReviewButton>
                            </div>
                          ) : (
                            <p className="app-turn-meta">{hunk.resolution === 'accepted' ? 'Applied.' : 'Discarded.'}</p>
                          )}
                        </section>
                      ))}
                      {open ? (
                        <div className="starter-turn-actions">
                          <ReviewButton intent="accept" onClick={() => resolve(turn.id, null, 'accepted')}>Accept all</ReviewButton>
                          <ReviewButton intent="reject" onClick={() => resolve(turn.id, null, 'rejected')}>Reject all</ReviewButton>
                        </div>
                      ) : null}
                    </ProposalCard>
                  );
                })}
              </Inset>
            }
            live={<div className="starter-live"><p>{live ? 'Replying' : 'No reply in progress.'}</p></div>}
            status={
              <div className="starter-status">
                <p className="starter-status-label">{shell.status}</p>
                <p className="starter-status-detail">{shell.detail}</p>
              </div>
            }
            composer={
              <ComposerFrame tone="conversation" busy={live}>
                <form className="starter-composer" onSubmit={send}>
                  <label className="starter-composer-label" htmlFor="app-composer-input">
                    Message · {admitted.length} context {admitted.length === 1 ? 'source' : 'sources'} attached
                  </label>
                  <textarea
                    id="app-composer-input"
                    className="starter-composer-input"
                    rows={2}
                    placeholder="Ask anything. Type @ to add a file, / for commands."
                    value={draft}
                    onChange={(event) => setDraft(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === 'Escape' && live) {
                        event.preventDefault();
                        stop();
                      } else if (event.key === 'Enter' && !event.shiftKey) {
                        event.preventDefault();
                        event.currentTarget.form?.requestSubmit();
                      }
                    }}
                  />
                  {live ? (
                    <button type="button" className="starter-button" onClick={stop}>Stop</button>
                  ) : (
                    <button type="submit" className="starter-button starter-button-primary">Send</button>
                  )}
                </form>
              </ComposerFrame>
            }
            hints={<p className="starter-hints">Enter sends. Shift and Enter adds a line. Esc stops a reply.</p>}
          />
        </Rail.Content>
        {/* ContextInspector renders an <h3>; this <h2> keeps the heading order intact. */}
        <Rail.Rail aria-labelledby="app-context-title" className="app-context">
          <h2 id="app-context-title" className="app-proposal-title">Context</h2>
          <ContextInspector title="In this chat" sources={admitted} empty={<p className="app-empty">Nothing attached.</p>} />
          <ContextInspector title="Suggested" sources={suggested} empty={<p className="app-empty">No suggestions.</p>} />
        </Rail.Rail>
      </Rail>
    </Stack>
  );
}
