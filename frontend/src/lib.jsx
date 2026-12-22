import {useCallback,useEffect,useState} from 'react'
export const token={get:()=>sessionStorage.getItem('t')||localStorage.getItem('t'),set:(v,keep)=>{sessionStorage.removeItem('t');localStorage.removeItem('t');v&&(keep?localStorage:sessionStorage).setItem('t',v)}}
export async function api(path,{method='GET',body,blob}={}){
  const r=await fetch('/api/v1'+path,{method,headers:{...(body&&!(body instanceof FormData)&&{'Content-Type':'application/json'}),...(token.get()&&{Authorization:'Bearer '+token.get()})},body:body instanceof FormData?body:body&&JSON.stringify(body)})
  if(r.status===401&&path!=='/auth/login'){token.set(null);dispatchEvent(new Event('logout'))}
  if(!r.ok){const j=await r.json().catch(()=>null);throw Error(j?.error?.message||'Request failed. Is the backend running?')}
  return blob?r.blob():r.json()
}
export function useApi(path,every){
  const [data,setData]=useState(),[error,setError]=useState('')
  const load=useCallback(()=>api(path).then(d=>{setData(d);setError('')}).catch(e=>setError(e.message)),[path])
  useEffect(()=>{load();if(every){const i=setInterval(load,every);return()=>clearInterval(i)}},[load,every])
  return {data,error,load}
}
const colors={HEALTHY:'bg-green-100 text-green-800',ONLINE:'bg-green-100 text-green-800',WARNING:'bg-amber-100 text-amber-900',STALE:'bg-amber-100 text-amber-900',CRITICAL:'bg-red-100 text-red-800',OFFLINE:'bg-red-100 text-red-800',HIGH:'bg-red-100 text-red-800'}
export const Tag=({v})=><span className={'rounded px-2 py-0.5 text-xs font-medium '+(colors[v]||'bg-slate-200')}>{String(v??'No data').replaceAll('_',' ')}</span>
export const Err=({e})=>e?<p role="alert" className="text-red-700">{e}</p>:null
export const when=s=>s?new Date(s).toLocaleString('en-IN'):'—'
