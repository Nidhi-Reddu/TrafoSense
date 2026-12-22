import {useEffect,useState} from 'react'
import {createRoot} from 'react-dom/client'
import './index.css'
import {api,token} from './lib.jsx'
import {Dashboard,Detail,Maintenance} from './pages.jsx'
import {Landing,Monitor,Alerts,Reports,Data,Settings} from './more.jsx'
import {Gauge,Activity,Brain,Wrench,Bell,FileText,Database,Cog,Menu} from 'lucide-react'

function Login({done}){
  const [f,set]=useState({identifier:'',password:''}),[err,setErr]=useState(''),[keep,setKeep]=useState(false),[note,setNote]=useState('')
  const go=async e=>{e.preventDefault();try{const r=await api('/auth/login',{method:'POST',body:{...f,remember_me:keep}});token.set(r.access_token,keep);done()}catch(x){setErr(x.message)}}
  return <form onSubmit={go} className="card max-w-sm mx-auto mt-24 space-y-3">
    <h1 className="text-3xl font-bold">TrafoSense</h1><p>Predict early. Protect smarter.</p>
    <input className="input" placeholder="Email or username" required value={f.identifier} onChange={e=>set({...f,identifier:e.target.value})}/>
    <input className="input" type="password" placeholder="Password" required value={f.password} onChange={e=>set({...f,password:e.target.value})}/>
    {err&&<p className="text-red-700">{err}</p>}<label className="block"><input type="checkbox" checked={keep} onChange={e=>setKeep(e.target.checked)}/> Remember me</label><button className="btn w-full">Sign in</button><button type="button" className="underline" onClick={()=>api('/auth/forgot-password',{method:'POST',body:{identifier:f.identifier}}).then(r=>setNote(r.message)).catch(x=>setErr(x.message))}>Forgot password</button><p>{note}</p></form>
}
function App(){
  const [auth,setAuth]=useState(!!token.get()),[hash,setHash]=useState(location.hash),[open,setOpen]=useState(innerWidth>700)
  useEffect(()=>{const h=()=>setHash(location.hash),o=()=>setAuth(false);addEventListener('hashchange',h);addEventListener('logout',o)
    return()=>{removeEventListener('hashchange',h);removeEventListener('logout',o)}},[])
  const [,page='',id]=hash.split('/')
  if(!auth)return page==='login'?<Login done={()=>{location.hash='#/';setAuth(true)}}/>:<Landing/>
  const out=async()=>{await api('/auth/logout',{method:'POST'}).catch(()=>{});token.set(null);setAuth(false)}
  const Page={monitor:Monitor,predict:Monitor,maintenance:Maintenance,alerts:Alerts,reports:Reports,data:Data,settings:Settings}[page]
  return <div className="flex min-h-screen"><nav className={'bg-[#0b1730] text-white p-3 space-y-3 print:hidden '+(open?'w-52':'w-14')}>
    <button aria-label="Toggle menu" onClick={()=>setOpen(!open)}><Menu/></button>{open&&<b className="block text-xl">TrafoSense</b>}
    {[['','Dashboard',Gauge],['monitor','Monitoring',Activity],['predict','AI Prediction',Brain],['maintenance','Maintenance',Wrench],['alerts','Alerts',Bell],['reports','Reports',FileText],['data','Data',Database],['settings','Settings',Cog]].map(([p,l,I])=><a key={p} href={'#/'+p} title={l} className={'flex gap-2 py-1 '+(page===p?'text-sky-400':'')}><I size={20}/>{open&&l}</a>)}
    <button onClick={out}>{open?'Sign out':'⏻'}</button></nav>
    <main className="flex-1 min-w-0 p-4 space-y-4">{page==='t'?<Detail key={id} code={decodeURIComponent(id)}/>:Page?<Page key={page} page={page}/>:<Dashboard/>}</main></div>
}
createRoot(document.getElementById('root')).render(<App/>)
