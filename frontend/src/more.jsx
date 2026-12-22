import {useState} from 'react'
import {api,useApi,Tag,Err,when} from './lib.jsx'
import {Table,useAct,Detail} from './pages.jsx'

export const Landing=()=><main className="max-w-4xl mx-auto p-6 space-y-8"><header className="bg-[#0b1730] text-white rounded-md p-8 space-y-4"><b className="text-sky-400">TrafoSense: Predict Early. Protect Smarter.</b><h1 className="text-4xl font-bold">AI-Powered Transformer Health Monitoring &amp; Predictive Maintenance</h1><p>Watch distribution transformers, spot trouble and plan maintenance before a failure.</p><a className="inline-block bg-blue-600 rounded px-4 py-2" href="#/login">Get started</a></header>
  <ul className="grid sm:grid-cols-2 gap-3">{['Real-time transformer monitoring','AI-based failure prediction','Transformer health assessment','Predictive maintenance','Smart alerts and notifications'].map(f=><li key={f} className="card">{f}</li>)}</ul>
  <section><h2 className="text-xl font-bold">About</h2><p>TrafoSense combines ESP32 sensor readings with separate historical analysis to help electricity maintenance teams act early.</p></section>
  <section><h2 className="text-xl font-bold">Team</h2><p>Add your team names and contact email here.</p></section></main>

export function Monitor({page}){
  const t=useApi('/transformers?page_size=200'),[code,set]=useState(''),c=code||t.data?.items[0]?.code
  return <><h1 className="text-xl font-bold">{page==='predict'?'AI prediction and failure analysis':'Transformer monitoring'}</h1><Err e={t.error}/><select aria-label="Transformer" className="input !w-64" value={c||''} onChange={v=>set(v.target.value)}>{t.data?.items.map(x=><option key={x.code}>{x.code}</option>)}</select>{c&&<Detail key={c} code={c}/>}</>
}
export function Alerts(){
  const a=useApi('/alerts?page_size=200',10000),[e,act]=useAct(),[sev,set]=useState('')
  const move=(id,k)=>act(async()=>{await api(`/alerts/${id}/${k}`,{method:'POST'});a.load()})
  return <section className="card"><h1 className="text-xl font-bold">Alerts and notifications</h1><Err e={a.error||e}/><select aria-label="Severity" className="input !w-48" value={sev} onChange={v=>set(v.target.value)}><option value="">All severities</option><option>WARNING</option><option>CRITICAL</option></select>
    <Table head={['ID','Unit','Type','Severity','Time','Description','Status','Actions']}>{a.data?.items.filter(x=>!sev||x.severity===sev).map(x=><tr key={x.id}><td>{x.id}</td><td>{x.transformer_id}</td><td>{x.alert_type.replaceAll('_',' ')}</td><td><Tag v={x.severity}/></td><td>{when(x.timestamp)}</td><td>{x.description} {x.is_demo&&<Tag v="DEMO"/>}</td><td>{x.status}</td><td className="space-x-2 whitespace-nowrap">{x.status!=='RESOLVED'&&<><button className="underline" onClick={()=>move(x.id,'acknowledge')}>Acknowledge</button><button className="underline" onClick={()=>move(x.id,'resolve')}>Resolve</button></>}<a className="underline" href={'#/t/'+x.transformer_id}>View</a></td></tr>)}</Table></section>
}
export function Reports(){
  const [e,act]=useAct(),[type,setType]=useState('health'),[period,setP]=useState('weekly'),[rep,setRep]=useState()
  const q=`period=${period}`
  const view=()=>act(async()=>setRep(await api(`/reports/${type}?${q}`)))
  const get=f=>act(async()=>{const u=URL.createObjectURL(await api(`/reports/export/${f}?type=${type}&${q}`,{blob:true}));Object.assign(document.createElement('a'),{href:u,download:`trafosense_${type}.${f}`}).click();URL.revokeObjectURL(u)})
  const cols=Object.keys(rep?.rows[0]||{})
  return <section className="card space-y-3"><h1 className="text-xl font-bold">Reports and analytics</h1><Err e={e}/><div className="flex flex-wrap gap-2 print:hidden">
    <select aria-label="Report" className="input !w-48" value={type} onChange={v=>{setType(v.target.value);setRep()}}>{['health','predictions','maintenance','alerts'].map(x=><option key={x}>{x}</option>)}</select>
    <select aria-label="Period" className="input !w-36" value={period} onChange={v=>{setP(v.target.value);setRep()}}>{['daily','weekly','monthly'].map(x=><option key={x}>{x}</option>)}</select>
    <button className="btn" onClick={view}>Generate report</button><button className="btn" onClick={()=>get('pdf')}>Download PDF</button><button className="btn" onClick={()=>get('csv')}>Export CSV</button><button className="btn" onClick={()=>print()}>Print</button></div>
    {rep&&<><h2 className="font-bold">{rep.report}</h2>{!cols.length&&<p>No records in this period.</p>}<Table head={cols}>{rep.rows.map((r,i)=><tr key={i}>{cols.map(c=><td key={c}>{String(r[c]??'—')}</td>)}</tr>)}</Table></>}</section>
}
export function Data(){
  const s=useApi('/datasets/status'),[e,act]=useAct(),[up,setUp]=useState(),[val,setVal]=useState()
  const upload=f=>f&&act(async()=>{const b=new FormData();b.append('file',f);setVal();setUp(await api('/datasets/upload',{method:'POST',body:b}));s.load()})
  const check=imp=>act(async()=>{setVal(await api('/datasets/validate',{method:'POST',body:{dataset_id:up.dataset_id,import_records:imp}}));s.load()})
  return <section className="card space-y-3"><h1 className="text-xl font-bold">Data management</h1><p>Files stay on this machine’s backend. Do not upload the hackathon dataset to a publicly hosted copy.</p><Err e={s.error||e}/>
    <input type="file" accept=".csv" onChange={v=>upload(v.target.files[0])}/>
    {up&&<><Table head={up.columns}>{up.preview.map((r,i)=><tr key={i}>{up.columns.map(c=><td key={c}>{r[c]??'—'}</td>)}</tr>)}</Table><button className="btn mr-2" onClick={()=>check(false)}>Validate</button><button className="btn" onClick={()=>check(true)}>Import</button></>}
    {val&&<div><p>{val.status}, {val.rows} rows, {val.duplicate_rows} duplicates</p><p>Missing values: {Object.entries(val.missing_values).map(([k,v])=>k+': '+v).join(', ')||'none'}</p>{val.errors.map(x=><p key={x} className="text-red-700">{x}</p>)}</div>}
    {s.data&&<><p>Historical records: {s.data.historical_records}. Model: {s.data.model.status}. {s.data.training_note}</p>{s.data.datasets.map(d=><p key={d.id}>{d.name}: {d.status}</p>)}</>}</section>
}
export function Settings(){
  const me=useApi('/auth/me'),m=useApi('/models/status'),ev=useApi('/models/evaluation'),sys=useApi('/health'),[e,act]=useAct(),[f,set]=useState({current_password:'',new_password:''}),[ok,setOk]=useState('')
  const save=ev2=>{ev2.preventDefault();setOk('');act(async()=>{await api('/auth/change-password',{method:'POST',body:f});setOk('Password changed')})}
  const notify=v=>act(async()=>{await api('/users/me/preferences',{method:'PUT',body:{alerts:v}});me.load()})
  return <><h1 className="text-xl font-bold">Settings</h1><Err e={me.error||e}/>
    <section className="card"><b>Profile</b><p>{me.data?.full_name}, {me.data?.email}, {me.data?.role}</p><label><input type="checkbox" checked={!!me.data?.notification_prefs.alerts} onChange={v=>notify(v.target.checked)}/> Alert notifications (saved preference; no email service yet)</label></section>
    <form onSubmit={save} className="card space-y-2 max-w-md"><b>Change password</b>{Object.keys(f).map(k=><input key={k} type="password" className="input" required minLength={k==='new_password'?10:1} placeholder={k.replace('_',' ')} value={f[k]} onChange={v=>set({...f,[k]:v.target.value})}/>)}<button className="btn">Change password</button><p>{ok}</p></form>
    <section className="card"><b>System and model</b><p>Demo mode: {sys.data?.demo_mode?'on':'off'}. Model: {m.data?.status} {m.data?.version}. {m.data?.message}</p>{ev.data?.evaluations.map(x=><p key={x.split} className="text-sm break-words">{x.split}: {JSON.stringify(x.metrics)}</p>)}</section></>
}
