import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useAuth } from '@/contexts/AuthContext';
import api from '@/lib/api';
import FederationRoundInspector from '@/components/FederationRoundInspector';
import type { Federation, FederationCreated } from './types';
import { downloadFile } from '@/lib/format';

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
  const [protocolId, setProtocolId] = useState('pima-logreg-fixed-v1');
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
    <div className="card text-sm space-y-2"><p><b>Local CSV → local training → model updates → weighted FedAvg → shared global model.</b></p><p className="text-[var(--color-text-secondary)]">Choose one shared input profile for all four hospitals. Updates are visible to the coordinator and may leak information; secure aggregation and clinical validation are not provided. Use public or fictional datasets for the research pilot.</p></div>
    {error && <p className="card text-sm" role="alert">{error}</p>}
    {loadError && <p className="card text-sm" role="alert">{loadError} The page will retry automatically.</p>}
    {admin && !id && <form className="card space-y-5" onSubmit={async e => {
      e.preventDefault(); setBusy(true); setError('');
      try { const result = await api.createFederation({ name, hospitalIds, numRounds: rounds, protocolId }); setCredentials(result); setRevealed(null); setQuery({ session: result.session.id }); }
      catch (e) { setError((e as Error).message); } finally { setBusy(false); }
    }}><div><h2 className="text-xl font-medium">Start a collaboration</h2><p className="text-sm text-[var(--color-text-secondary)] mt-1">Select four hospitals, then start one client at each location. Session credentials expire after six hours.</p></div>
      <div className="grid md:grid-cols-2 gap-5"><label className="text-sm">Session name<input className="input mt-2" value={name} minLength={2} maxLength={160} required onChange={e => setName(e.target.value)} /></label><label className="text-sm">Training rounds<input className="input mt-2" type="number" min={1} max={50} required value={rounds} onChange={e => setRounds(Number(e.target.value))} /></label></div>
      <label className="block text-sm">Shared input profile<select className="input mt-2" value={protocolId} onChange={e=>{setProtocolId(e.target.value);setRounds(e.target.value==='clinical-poly-logreg-v1'?40:e.target.value==='iraqi-research-mlp-fedavg-v2'?13:e.target.value==='iraqi-mlp-fedavg-v1'?30:20);}}><option value="pima-logreg-fixed-v1">PIMA research · eight numeric measurements</option><option value="clinical-poly-logreg-v1">Clinical & demographic research · HbA1c and glucose</option><option value="iraqi-research-mlp-fedavg-v2">Iraqi research encoder · 61→64→32→1 neural FedAvg</option><option value="iraqi-mlp-fedavg-v1">Iraqi compact · 11→32→16→1 neural FedAvg</option></select></label>
      <p className="text-sm text-[var(--color-text-secondary)]">{protocolId==='clinical-poly-logreg-v1'?'Use the Kaggle clinical CSVs prepared with scripts/prepare_kaggle_hospitals.py. This profile classifies current status using contemporaneous lab measurements; it does not forecast future diabetes. All four files need the same clinical schema.':protocolId==='iraqi-research-mlp-fedavg-v2'?'Uses the frozen public fold-0 development encoder: 11 raw fields expand to 61 inputs, followed by 64→32→1 ReLU layers. All clients share these coordinates. This model has its own held-out evaluation; offline CV scores do not apply. Use the frozen test partition when verifying against this public reference encoder.':protocolId==='iraqi-mlp-fedavg-v1'?'Use four separate Iraqi CSVs including local ID, No_Pation and CLASS. Each client trains the shared 11→32→16→1 ReLU network locally and sends only its clipped parameter delta, training count and final confusion counts.':'Use the public PIMA partitions or the fictional mock-hospital CSVs. These files cannot be mixed with the clinical-demographic schema.'}</p>
      <div className="grid sm:grid-cols-2 gap-5">{hospitalIds.map((value, i) => <label key={i} className="text-sm">Hospital {i + 1}<select required className="input mt-2" value={value} onChange={e => setHospitalIds(hospitalIds.map((v, j) => j === i ? e.target.value : v))}><option value="">Choose a hospital</option>{hospitals.map(h => <option key={h.id} value={h.id} disabled={hospitalIds.includes(h.id) && value !== h.id}>{h.name}</option>)}</select></label>)}</div>
      {hospitals.length < 4 && <p className="text-sm">Create at least four hospitals in <Link className="underline" to="/admin">Administration</Link> first.</p>}
      <button className="btn-primary" disabled={busy || hospitals.length < 4}>{busy ? 'Creating…' : 'Create session'}</button>
    </form>}
    {credentials && credentials.session.id === id && <section className="card space-y-4" aria-label="One-time client credentials"><h2 className="text-xl font-medium">Connect the four clients</h2><p className="text-sm">Keep each key private and share it only with its hospital operator. Keys are shown here once and are lost on refresh. Lost keys require cancelling this session and creating a new one.</p>
      {credentials.credentials.map(c => <div key={c.hospitalId} className="border-t border-[var(--color-border)] pt-3 space-y-2"><div className="flex items-center justify-between gap-3"><span className="font-medium">{c.name}</span><button className="btn-secondary" onClick={() => setRevealed(revealed === c.hospitalId ? null : c.hospitalId)}>{revealed === c.hospitalId ? 'Hide key' : 'Reveal key'}</button></div>{revealed === c.hospitalId && <input aria-label={`${c.name} client key`} className="input font-mono text-xs" readOnly value={c.key} />}</div>)}
      <p className="text-sm">On Windows, open <code>scripts/start-hospital-client.cmd</code>. Enter this coordinator address and session ID, browse this hospital’s local CSV, paste its session key and choose <b>Connect &amp; train</b>. The key is kept in memory and the CSV stays on that machine.</p>
      <pre className="overflow-x-auto text-xs border rounded p-4">{`scripts\\start-hospital-client.cmd -Server "${window.location.origin}" -Session "${id}"`}</pre>
      <details><summary className="cursor-pointer text-sm">Advanced: connect with the Python command line</summary><p className="text-sm mt-3">Install <code>backend/hospital-client/requirements.txt</code>. In PowerShell, enter the key without putting it in command history:</p>
      <pre className="overflow-x-auto text-xs border rounded p-4">{`$clientSecret = Read-Host 'Hospital session key' -AsSecureString\n$env:FEDHEALTH_CLIENT_KEY = [Net.NetworkCredential]::new('', $clientSecret).Password\npython backend/hospital-client/agent.py --server ${window.location.origin} --session ${id} --csv "path/to/this-hospital.csv"\nRemove-Item Env:FEDHEALTH_CLIENT_KEY`}</pre></details><p className="text-xs text-[var(--color-text-muted)]">{import.meta.env.DEV ? 'This local origin forwards client requests through Vite’s API proxy. Keep the frontend and API running.' : 'Use this app’s HTTPS origin as shown above.'} Each client needs only its own CSV and key.</p><button className="btn-secondary" onClick={() => { setCredentials(null); setRevealed(null); }}>Dismiss keys</button>
    </section>}
    {id && loading && <p role="status">Loading session…</p>}
    {selected && <>
      <section className="card"><div className="flex flex-wrap justify-between gap-4"><div><h2 className="text-lg font-medium">Collaboration progress</h2><p className="text-sm mt-2">Training round {Math.min(selected.currentRound,selected.numRounds)} of {selected.numRounds} · Final evaluations {selected.evaluatedCount} of 4</p></div><button className="btn-secondary" onClick={()=>downloadFile(`fedhealth-federation-${selected.id}.json`,JSON.stringify({schemaVersion:1,sessionId:selected.id,name:selected.name,status:selected.status,createdAt:selected.createdAt,profile:selected.protocolId,trainingRounds:selected.numRounds,currentRound:selected.currentRound,evaluatedHospitals:selected.evaluatedCount,modelId:selected.modelId,metrics:selected.metrics??null,notice:'Research collaboration summary. Counts are reported by clients; no clinical validation, secure aggregation or raw patient data are included.'},null,2),'application/json')}>Export session report</button></div><progress className="w-full h-2 mt-4 accent-[var(--color-primary-600)]" aria-label="Completed training rounds" max={selected.numRounds} value={selected.status==='completed'||selected.status==='evaluating'?selected.numRounds:Math.max(0,selected.currentRound-1)}/><p className="text-xs text-[var(--color-text-muted)] mt-3">Training completion and final held-out evaluation are separate stages. Only an administrator-reviewed model can serve assessments.</p></section>
      <section className="card space-y-5"><div className="flex flex-wrap justify-between gap-3"><div><h2 className="text-xl font-medium">{selected.name}</h2><p className="text-sm mt-1 capitalize">{selected.status} · Round {selected.currentRound} of {selected.numRounds}</p></div><button className="btn-secondary" onClick={() => setQuery({})}>All sessions</button></div>
        <p className="text-sm text-[var(--color-text-secondary)]">{selected.status === 'training' ? `Waiting for this round’s updates: ${selected.receivedCount}/4. All four are required.` : selected.status === 'evaluating' ? `Final local evaluations received: ${selected.evaluatedCount}/4.` : selected.status === 'completed' ? 'All four hospitals completed the fixed training schedule and reported held-out test counts.' : 'This session no longer accepts client updates.'}</p>
        <div className="divide-y divide-[var(--color-border)]">{selected.participants.map(p => <div className="py-3 flex flex-wrap justify-between gap-2 text-sm" key={p.hospitalId}><span>{p.name}</span><span>{selected.trainingCounts?.[p.hospitalId] ? `${selected.trainingCounts[p.hospitalId]} training records reported` : 'Training count unavailable'}{selected.status === 'training' && (selected.submittedHospitalIds?.includes(p.hospitalId) ? ' · Update received' : admin || p.hospitalId === user?.hospitalId ? ' · Waiting for update' : '')}{selected.evaluations?.[p.hospitalId] && ` · ${selected.evaluations[p.hospitalId].testCount} held-out test records evaluated`}</span></div>)}</div>
        <p className="text-xs text-[var(--color-text-muted)]">Input profile: {selected.protocolId==='clinical-poly-logreg-v1'?'Clinical & demographic current-status research':selected.protocolId==='iraqi-research-mlp-fedavg-v2'?'Iraqi research encoder · 6,081-parameter neural FedAvg':selected.protocolId==='iraqi-mlp-fedavg-v1'?'Iraqi compact · 929-parameter neural FedAvg':'PIMA research'}<br />Session ID: {selected.id}<br />Client access {new Date(selected.expiresAt).getTime() <= Date.now() ? 'expired' : 'expires'} {new Date(selected.expiresAt).toLocaleString()}. Counts are reported by clients.</p>
        {admin && ['training', 'evaluating'].includes(selected.status) && <button className="btn-secondary" disabled={busy} onClick={() => void action('cancel')}>Cancel session</button>}
        {admin && selected.status === 'completed' && !selected.modelId && <button className="btn-primary" disabled={busy} onClick={() => void action('register')}>{busy ? 'Registering…' : 'Register global model candidate'}</button>}
        {selected.modelId && !admin && <p className="text-sm">Global model registered. The model registry records its administrator release status.</p>}{selected.modelId && admin && <p className="text-sm">Global model registered. <Link className="underline" to={`/models?model=${encodeURIComponent(selected.modelId)}`}>View its release status in the model registry</Link>.</p>}
      </section>
      {selected.metrics && <section className="card"><h2 className="text-xl font-medium">Final held-out results</h2><div className="grid sm:grid-cols-3 gap-6 mt-5">{[['Accuracy', selected.metrics.accuracy], ['Recall', selected.metrics.recall], ['Positive F1', selected.metrics.f1_score], ['Specificity', selected.metrics.specificity], ['Minority F1', selected.metrics.negative_f1], ['Balanced accuracy', selected.metrics.balanced_accuracy]].map(([label, value]) => <div key={String(label)}><p className="text-sm">{label}</p><p className="text-2xl mt-1">{(Number(value) * 100).toFixed(1)}%</p></div>)}</div><p className="text-xs text-[var(--color-text-muted)] mt-4">Combined confusion counts from {selected.metrics.num_test_samples} locally held-out test records. Client reported; no pooled ROC-AUC or clinical validation.</p>{selected.metrics.confusion_matrix&&<details className="text-sm mt-5"><summary className="cursor-pointer font-medium">Class balance and confusion counts</summary><p className="mt-3">Always-negative comparison: {(100*selected.metrics.confusion_matrix[0].reduce((a,b)=>a+b,0)/selected.metrics.num_test_samples).toFixed(2)}% accuracy. Positive-class precision: {(100*Number(selected.metrics.precision)).toFixed(2)}%.</p><p className="mt-2">Correct negatives: {selected.metrics.confusion_matrix[0][0]} · False positives: {selected.metrics.confusion_matrix[0][1]} · Missed positives: {selected.metrics.confusion_matrix[1][0]} · Correct positives: {selected.metrics.confusion_matrix[1][1]}.</p><p className="text-xs text-[var(--color-text-muted)] mt-2">Accuracy must be read with both classes’ recall and F1; the Iraqi source contains mostly positive labels.</p></details>}</section>}
      {!!selected.rounds?.length && <FederationRoundInspector rounds={selected.rounds} remoteClients hospitalNames={Object.fromEntries(selected.participants.map(p => [p.clientId, p.name]))} />}
    </>}
    {!id && <section className="card"><h2 className="text-xl font-medium mb-4">Sessions</h2>{loading ? <p role="status">Loading sessions…</p> : sessions.length ? <div className="divide-y divide-[var(--color-border)]">{sessions.map(s => <button className="w-full text-left py-4 flex justify-between gap-4" key={s.id} onClick={() => setQuery({ session: s.id })}><span>{s.name}</span><span className="text-sm capitalize">{s.status} · {s.currentRound}/{s.numRounds}</span></button>)}</div> : <p className="text-sm text-[var(--color-text-secondary)]">No hospital collaborations yet. {admin ? 'Create a session above to connect four clients.' : 'Your administrator will invite your hospital to a session.'}</p>}</section>}
  </div>;
}
