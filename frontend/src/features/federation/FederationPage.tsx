import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useAuth } from '@/contexts/AuthContext';
import api from '@/lib/api';
import FederationRoundInspector from '@/components/FederationRoundInspector';
import type { Federation, FederationCreated } from './types';

export default function FederationPage() {
  const { user } = useAuth();
  const admin = user?.role === 'admin';
  const [query, setQuery] = useSearchParams();
  const id = query.get('session');
  const [sessions, setSessions] = useState<Federation[]>([]);
  const [selected, setSelected] = useState<Federation | null>(null);
  const [hospitals, setHospitals] = useState<{ id: string; name: string }[]>([]);
  const [hospitalIds, setHospitalIds] = useState<string[]>(['', '', '', '']);
  const [name, setName] = useState('Four-hospital collaboration');
  const [rounds, setRounds] = useState(20);
  const [credentials, setCredentials] = useState<FederationCreated | null>(null);
  const [revealed, setRevealed] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [loadError, setLoadError] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let disposed = false, running = false;
    setSelected(null); setLoading(true);
    const refresh = async () => {
      if (running) return;
      running = true;
      try {
        const [list, detail] = await Promise.all([api.getFederations(), id ? api.getFederation(id) : Promise.resolve(null)]);
        if (!disposed) { setSessions(list); setSelected(detail); setLoadError(''); }
      } catch (e) { if (!disposed) setLoadError((e as Error).message); }
      finally { running = false; if (!disposed) setLoading(false); }
    };
    void refresh(); const timer = window.setInterval(refresh, 4000);
    return () => { disposed = true; window.clearInterval(timer); };
  }, [id]);
  useEffect(() => { if (admin) void api.getHospitals().then(setHospitals).catch(e => setError(e.message)); }, [admin]);
  const action = async (action: 'cancel' | 'register') => {
    if (!id) return;
    setBusy(true); setError('');
    try {
      setSelected(await api.federationAction(id, action));
      if (action === 'cancel') { setCredentials(null); setRevealed(null); }
    }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  };
  return <div className="space-y-6">
    <header><p className="text-xs uppercase tracking-widest text-[var(--color-text-muted)]">Research workspace</p><h1 className="text-3xl font-semibold mt-2">Hospital federation</h1><p className="mt-3 text-[var(--color-text-secondary)] max-w-3xl">Four hospitals train the same starting model on their own machines. Only parameter changes and aggregate counts reach this coordinator.</p></header>
    <div className="card text-sm space-y-2"><p><b>Local CSV → local training → model updates → weighted FedAvg → shared global model.</b></p><p className="text-[var(--color-text-secondary)]">Research pilot using a fixed diabetes schema. Updates are visible to the coordinator and may leak information; secure aggregation and clinical validation are not provided. For the guide demo, use the four public-data CSVs.</p></div>
    {error && <p className="card text-sm" role="alert">{error}</p>}
    {loadError && <p className="card text-sm" role="alert">{loadError} The page will retry automatically.</p>}
    {admin && !id && <form className="card space-y-5" onSubmit={async e => {
      e.preventDefault(); setBusy(true); setError('');
      try { const result = await api.createFederation({ name, hospitalIds, numRounds: rounds }); setCredentials(result); setRevealed(null); setQuery({ session: result.session.id }); }
      catch (e) { setError((e as Error).message); } finally { setBusy(false); }
    }}><div><h2 className="text-xl font-medium">Start a collaboration</h2><p className="text-sm text-[var(--color-text-secondary)] mt-1">Select four hospitals, then start one client at each location. Session credentials expire after six hours.</p></div>
      <div className="grid md:grid-cols-2 gap-5"><label className="text-sm">Session name<input className="input mt-2" value={name} minLength={2} maxLength={160} required onChange={e => setName(e.target.value)} /></label><label className="text-sm">Training rounds<input className="input mt-2" type="number" min={1} max={50} required value={rounds} onChange={e => setRounds(Number(e.target.value))} /></label></div>
      <div className="grid sm:grid-cols-2 gap-5">{hospitalIds.map((value, i) => <label key={i} className="text-sm">Hospital {i + 1}<select required className="input mt-2" value={value} onChange={e => setHospitalIds(hospitalIds.map((v, j) => j === i ? e.target.value : v))}><option value="">Choose a hospital</option>{hospitals.map(h => <option key={h.id} value={h.id} disabled={hospitalIds.includes(h.id) && value !== h.id}>{h.name}</option>)}</select></label>)}</div>
      {hospitals.length < 4 && <p className="text-sm">Create at least four hospitals in <Link className="underline" to="/admin">Administration</Link> first.</p>}
      <button className="btn-primary" disabled={busy || hospitals.length < 4}>{busy ? 'Creating…' : 'Create session'}</button>
    </form>}
    {credentials && credentials.session.id === id && <section className="card space-y-4" aria-label="One-time client credentials"><h2 className="text-xl font-medium">Connect the four clients</h2><p className="text-sm">Keep each key private and share it only with its hospital operator. Keys are shown here once and are lost on refresh. Lost keys require cancelling this session and creating a new one.</p>
      {credentials.credentials.map(c => <div key={c.hospitalId} className="border-t border-[var(--color-border)] pt-3 space-y-2"><div className="flex items-center justify-between gap-3"><span className="font-medium">{c.name}</span><button className="btn-secondary" onClick={() => setRevealed(revealed === c.hospitalId ? null : c.hospitalId)}>{revealed === c.hospitalId ? 'Hide key' : 'Reveal key'}</button></div>{revealed === c.hospitalId && <input aria-label={`${c.name} client key`} className="input font-mono text-xs" readOnly value={c.key} />}</div>)}
      <p className="text-sm">On each client machine, install <code>backend/hospital-client/requirements.txt</code>. In PowerShell, enter that hospital’s key without putting it in your command history:</p>
      <pre className="overflow-x-auto text-xs border rounded p-4">{`$clientSecret = Read-Host 'Hospital session key' -AsSecureString\n$env:FEDHEALTH_CLIENT_KEY = [Net.NetworkCredential]::new('', $clientSecret).Password\npython backend/hospital-client/agent.py --server ${window.location.origin} --session ${id} --csv "path/to/this-hospital.csv"\nRemove-Item Env:FEDHEALTH_CLIENT_KEY`}</pre><p className="text-xs text-[var(--color-text-muted)]">{import.meta.env.DEV ? 'This local origin forwards client requests through Vite’s API proxy. Keep the frontend and API running.' : 'Use this app’s HTTPS origin as shown above.'} Each client needs only its own CSV and key.</p><button className="btn-secondary" onClick={() => { setCredentials(null); setRevealed(null); }}>Dismiss keys</button>
    </section>}
    {id && loading && <p role="status">Loading session…</p>}
    {selected && <>
      <section className="card space-y-5"><div className="flex flex-wrap justify-between gap-3"><div><h2 className="text-xl font-medium">{selected.name}</h2><p className="text-sm mt-1 capitalize">{selected.status} · Round {selected.currentRound} of {selected.numRounds}</p></div><button className="btn-secondary" onClick={() => setQuery({})}>All sessions</button></div>
        <p className="text-sm text-[var(--color-text-secondary)]">{selected.status === 'training' ? `Waiting for this round’s updates: ${selected.receivedCount}/4. All four are required.` : selected.status === 'evaluating' ? `Final local evaluations received: ${selected.evaluatedCount}/4.` : selected.status === 'completed' ? 'All four hospitals completed the fixed training schedule and reported held-out test counts.' : 'This session no longer accepts client updates.'}</p>
        <div className="divide-y divide-[var(--color-border)]">{selected.participants.map(p => <div className="py-3 flex flex-wrap justify-between gap-2 text-sm" key={p.hospitalId}><span>{p.name}</span><span>{selected.trainingCounts?.[p.hospitalId] ? `${selected.trainingCounts[p.hospitalId]} training records reported` : 'Training count unavailable'}{selected.status === 'training' && (selected.submittedHospitalIds?.includes(p.hospitalId) ? ' · Update received' : admin || p.hospitalId === user?.hospitalId ? ' · Waiting for update' : '')}{selected.evaluations?.[p.hospitalId] && ` · ${selected.evaluations[p.hospitalId].testCount} held-out test records evaluated`}</span></div>)}</div>
        <p className="text-xs text-[var(--color-text-muted)]">Session ID: {selected.id}<br />Client access expires {new Date(selected.expiresAt).toLocaleString()}. Counts are reported by clients.</p>
        {admin && ['training', 'evaluating'].includes(selected.status) && <button className="btn-secondary" disabled={busy} onClick={() => void action('cancel')}>Cancel session</button>}
        {admin && selected.status === 'completed' && !selected.modelId && <button className="btn-primary" disabled={busy} onClick={() => void action('register')}>{busy ? 'Registering…' : 'Register global model candidate'}</button>}
        {selected.modelId && !admin && <p className="text-sm">Global candidate submitted for administrator review.</p>}{selected.modelId && admin && <p className="text-sm">Candidate registered. <Link className="underline" to={`/models?model=${encodeURIComponent(selected.modelId)}`}>Review it in the model registry</Link> before activation.</p>}
      </section>
      {selected.metrics && <section className="card"><h2 className="text-xl font-medium">Final held-out results</h2><div className="grid sm:grid-cols-3 gap-6 mt-5">{[['Accuracy', selected.metrics.accuracy], ['Recall', selected.metrics.recall], ['F1 score', selected.metrics.f1_score]].map(([label, value]) => <div key={String(label)}><p className="text-sm">{label}</p><p className="text-2xl mt-1">{(Number(value) * 100).toFixed(1)}%</p></div>)}</div><p className="text-xs text-[var(--color-text-muted)] mt-4">Combined confusion counts from {selected.metrics.num_test_samples} locally held-out test records. Client reported; no pooled ROC-AUC or clinical validation.</p></section>}
      {!!selected.rounds?.length && <FederationRoundInspector rounds={selected.rounds} remoteClients hospitalNames={Object.fromEntries(selected.participants.map(p => [p.clientId, p.name]))} />}
    </>}
    {!id && <section className="card"><h2 className="text-xl font-medium mb-4">Sessions</h2>{loading ? <p role="status">Loading sessions…</p> : sessions.length ? <div className="divide-y divide-[var(--color-border)]">{sessions.map(s => <button className="w-full text-left py-4 flex justify-between gap-4" key={s.id} onClick={() => setQuery({ session: s.id })}><span>{s.name}</span><span className="text-sm capitalize">{s.status} · {s.currentRound}/{s.numRounds}</span></button>)}</div> : <p className="text-sm text-[var(--color-text-secondary)]">No hospital collaborations yet. {admin ? 'Create a session above to connect four clients.' : 'Your administrator will invite your hospital to a session.'}</p>}</section>}
  </div>;
}
