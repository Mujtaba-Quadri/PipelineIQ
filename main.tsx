import '@fontsource-variable/inter'
import {Workflow,Activity,ChartNoAxesCombined,ShoppingBag,LogOut,Download,Play,Database,Route,Layers,Timer,TriangleAlert,FileStack,RefreshCw,History,Radio} from 'lucide-react'
import {useEffect,useState,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import {ReactFlow,Background,Controls,MarkerType,Position} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import './style.css'

type Job={name:string;status:string;interval_s:number;last_seen:string;late:boolean;flagged:boolean;runs:number;note:string}
type Workspace={sql:string;jobs:Job[]}
type Run={id:number;duration_ms:number;status:string;received:string;note:string;flagged:boolean;score:number|null}
type Impact={root:string;nodes:string[];direct:string[];affected:string[][];edges:string[][];other:string[]}
type Stats={files:Record<string,number>;total:number;flags:number;groups:{group:string;category:string;count:number;median:number;flags:number;example:[string,string,number]}[]}
const number=(v:number)=>v.toLocaleString('en-US')
const stamp=(s:string)=>new Date(s).toLocaleString()
const state=(j:Job)=>j.status==='failure'?'Failed':j.late?'Overdue':j.flagged?'Slow':j.status==='success'?'Healthy':j.status==='running'?'Running':'Waiting'
async function request(path:string,body?:unknown){
 const r=await fetch('/api/'+path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Pipeline':'1'},body:body?JSON.stringify(body):undefined,cache:'no-store'})
 const text=await r.text()
 if(!r.ok){
   if(r.status===401)window.dispatchEvent(new Event('signedout'))
   let msg='Request failed ('+r.status+')'
   try{msg=JSON.parse(text).message||msg; if(msg.startsWith('{'))msg=JSON.parse(msg).detail}catch{}
   throw new Error(typeof msg==='string'?msg:'Check your inputs.')
 }
 return text?JSON.parse(text):null
}
function download(data:unknown){
 const a=document.createElement('a')
 a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
 a.download='pipeline-investigation.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
function Metrics({items}:{items:[string,number][]}){
 return <div className="metrics">{items.map(([label,n],i)=><section key={label}><aside>{[label==='At risk'?<TriangleAlert/>:<FileStack/>,label==='Failed or overdue'?<TriangleAlert/>:<Layers/>,label==='Indirect'?<Route/>:<Timer/>][i]}</aside><small>{label}</small><b>{number(n)}</b></section>)}</div>
}
function Diagram({graph,select}:{graph:Impact;select:(s:string)=>void}){
 const depths=new Map([[graph.root,0]])
 graph.affected.forEach(p=>depths.set(p[p.length-1],p.length-1))
 const slots=new Map<number,number>()
 const outside=new Map<string,number>()
 const parents=new Map<string,string[]>()
 for(const [s,t] of graph.edges) parents.set(t,[...(parents.get(t)||[]),s])
 const queue=graph.other.filter(n=>!parents.has(n))
 for(const n of queue)outside.set(n,0)
 const out=new Map<string,string[]>()
 for(const [s,t] of graph.edges)out.set(s,[...(out.get(s)||[]),t])
 for(let i=0;i<queue.length;i++){
   const parent=queue[i]
   for(const n of out.get(parent)||[])if(!depths.has(n)&&!outside.has(n)){
     outside.set(n,(outside.get(parent)||0)+1);queue.push(n)
   }
 }
 let maxRow=1
 const widths=new Map<number,number>()
 for(const x of depths.values()){widths.set(x,(widths.get(x)||0)+1);maxRow=Math.max(maxRow,widths.get(x)!)}
 const nodes=graph.nodes.map(id=>{
   const x=depths.get(id)??-1,col=x<0?-1-(outside.get(id)||0):x,y=slots.get(col)??0;slots.set(col,y+1)
   return {id,data:{label:id},position:{x:225*(x<0?outside.get(id)||0:x),y:95*y+(x<0?95*maxRow:0)},className:x<0?'off':x?'risk':'root',sourcePosition:Position.Right,targetPosition:Position.Left}
 })
 const edges=graph.edges.map(([source,target],i)=>({id:String(i),source,target,animated:depths.has(source),markerEnd:{type:MarkerType.ArrowClosed},style:{stroke:depths.has(source)?'#c4771c':'#94a3b8',strokeWidth:2}}))
 return <div className="graph"><ReactFlow key={JSON.stringify([graph.root,graph.edges])} nodes={nodes} edges={edges} fitView minZoom={0.02} nodesDraggable={false} nodesConnectable={false} onNodeClick={(_,n)=>select(n.id)}><Controls showInteractive={false}/><Background/></ReactFlow></div>
}
function Evidence({graph,jobs}:{graph:Impact;jobs:Job[]}){
 const upstream=new Map([[graph.root,0]])
 const children=new Map<string,string[]>()
 for(const [s,t] of graph.edges) children.set(t,[...(children.get(t)||[]),s])
 const queue=[graph.root]
 for(let i=0;i<queue.length;i++){
   const n=queue[i]
   for(const p of children.get(n)||[])if(!upstream.has(p)){
     upstream.set(p,(upstream.get(n)||0)+1);queue.push(p)
   }
 }
 const priority=(j:Job)=>j.status==='failure'?0:j.late?1:2
 const alerts=jobs.filter(j=>upstream.has(j.name)&&(j.late||j.flagged||j.status==='failure'))
   .sort((a,b)=>priority(a)-priority(b)||upstream.get(a.name)!-upstream.get(b.name)!)
 return <section><h2>Signals to investigate</h2>
 {alerts.length?<><p>Failures first, then missed signals and slow runs. Ties prefer closer dependencies.</p>
 {alerts.map(j=><div key={j.name} className="entry"><b>{j.name}</b> / {state(j)} / {upstream.get(j.name)} hops upstream<p>{stamp(j.last_seen)} {j.note}</p></div>)}</>:<p>No monitored warning on this source or its upstream dependencies.</p>}</section>
}
function Trace({ws,start,refresh}:{ws:Workspace;start:string;refresh:()=>Promise<void>}){
 const [sql,setSql]=useState(ws.sql),[root,setRoot]=useState(start)
 const [graph,setGraph]=useState<Impact|null>(null),[note,setNote]=useState('')
 const seq=useRef(0)
 async function trace(failed=root,save=false){
  const id=++seq.current
  setRoot(failed);setNote('Analyzing...');setGraph(null)
  try{
   const body={failed,sql}
   const data=await request('analyze',body)
   if(id!==seq.current)return
   if(save){await request('definition',body);await refresh()}
   if(id===seq.current){setGraph(data);setNote(save?'Saved to PostgreSQL.':'')}
  }catch(e){if(id===seq.current)setNote(String(e))}
 }
 useEffect(()=>{void trace()},[])
 function clear(){seq.current++;setGraph(null);setNote('')}
 return <><div className="title"><div><small>PIPELINE OPERATIONS</small><h1>Trace an incident</h1><p>Select a node to follow its downstream dependencies.</p></div>{graph&&<button onClick={()=>download({time:new Date(),graph,signals:ws.jobs.filter(j=>graph.nodes.includes(j.name))})}><Download/>Export report</button>}</div>
 <div className="split"><section><h2><Database/>Pipeline SQL</h2>
 <label>Failed table or view<input value={root} onChange={e=>{clear();setRoot(e.target.value)}}/></label>
 <label>PostgreSQL definitions<textarea spellCheck={false} value={sql} onChange={e=>{clear();setSql(e.target.value)}}/></label>
 <label>Import SQL file<input type="file" accept=".sql,.txt" onChange={async e=>{const f=e.target.files?.[0];if(f){clear();setSql(await f.text())}}}/></label>
 <div className="row"><button onClick={()=>trace()}>Trace impact</button><button className="light" onClick={()=>trace(root,true)}>Save SQL</button></div>
 <p role="status">{note}</p><p>Use CREATE VIEW or CREATE TABLE AS SELECT. SQL is parsed locally and never executed.</p></section>
 <div>{graph&&<>
 <Metrics items={[[ 'At risk',graph.affected.length],['Direct',graph.direct.length],['Indirect',graph.affected.length-graph.direct.length]]}/>
 <section><h2><Workflow/>Impact map</h2><div className="legend"><span>Selected source</span><span>Potentially affected</span><span>Outside path</span></div><Diagram graph={graph} select={n=>trace(n)}/></section>
 <Evidence graph={graph} jobs={ws.jobs}/><section><h2>Investigation paths</h2>
 {!graph.affected.length&&<p>No downstream objects found.</p>}
 {graph.affected.map(path=><div className="entry" key={path.at(-1)}>{path.join(' \u2192 ')}</div>)}
 <p>Static paths show possible impact. Check job history before attributing a failure.</p></section>
 </>}</div></div></>
}
function Monitor({ws,select,refresh}:{ws:Workspace;select:(n:string)=>void;refresh:()=>Promise<void>}){
 const [name,setName]=useState('raw.orders'),[seconds,setSeconds]=useState(300)
 const [active,setActive]=useState(''),[runs,setRuns]=useState<Run[]>([]),[msg,setMsg]=useState('')
 const [duration,setDuration]=useState(1200),[status,setStatus]=useState('success')
 const jobs=ws.jobs
 async function register(){
  try{await request('jobs',{name,seconds});await refresh();setActive(name.trim());setMsg('')}catch(e){setMsg(String(e))}
 }
 async function send(){
  try{await request('events',{job:active,eventId:crypto.randomUUID(),durationMs:duration,status,note:'Manual test event'});await refresh();setMsg('')}catch(e){setMsg(String(e))}
 }
 useEffect(()=>{
  let ok=true
  if(active)request('history?job='+encodeURIComponent(active)).then(r=>{if(ok)setRuns(r)}).catch(e=>setMsg(String(e)))
  return ()=>{ok=false}
 },[active,ws])
 return <><div className="title"><div><small>PIPELINE OPERATIONS</small><h1>Live monitors</h1><p>Checks refresh every five seconds. Use the exact SQL object name to connect a monitor to the graph.</p></div></div>
 <Metrics items={[[ 'Monitors',jobs.length],['Failed or overdue',jobs.filter(j=>j.late||j.status==='failure').length],['Slow runs',jobs.filter(j=>j.flagged).length]]}/>
 <section><h2>Register or edit a monitor</h2>
 <form className="row" onSubmit={e=>{e.preventDefault();void register()}}><label>Source name<input required value={name} onChange={e=>setName(e.target.value)}/></label>
 <label>Expected signal every (seconds)<input required type="number" min={5} max={31536000} value={seconds} onChange={e=>setSeconds(+e.target.value)}/></label>
 <button>Save monitor</button></form>
 <p>Send one signal per event using the Python client in the project folder. Missing signals turn overdue after this interval.</p>
 {msg&&<p role="alert">{msg}</p>}</section>
 <section><h2>Current status</h2>{!jobs.length&&<p>No monitors yet. Save raw.orders above to test the sample pipeline.</p>}
 {jobs.map(j=><div className="entry row" key={j.name}>
 <div className="expand"><b>{j.name}</b><p>{j.runs} signals  /  {j.interval_s}s interval  /  {j.runs?'Latest':'Registered'} {stamp(j.last_seen)}</p><p>{j.note}</p></div>
 <strong className={['Failed','Overdue','Slow'].includes(state(j))?'danger':'pill'}>{state(j)}</strong>
 <button className="light" onClick={()=>{setRuns([]);setActive(j.name);setName(j.name);setSeconds(j.interval_s)}}>History</button>
 <button onClick={()=>select(j.name)}>Trace impact</button></div>)}</section>
 {active&&<section><h2>Event history / {active}</h2>
 <div className="row"><label>Manual test<select value={status} onChange={e=>setStatus(e.target.value)}><option>success</option><option>failure</option><option>running</option></select></label>
 <label>Duration (ms)<input type="number" min={0} value={duration} onChange={e=>setDuration(+e.target.value)}/></label><button onClick={send}>Record test event</button>
 <button className="light" onClick={()=>download({job:active,runs})}><Download/>Export history</button></div>
 <p>Manual events are stored and count toward the baseline. Scoring starts after ten successful runs.</p>
 <div className="scroll">{runs.map(r=><div className="entry" key={r.id}>{stamp(r.received)}  /  <b>{r.status}</b>  /  {number(r.duration_ms)} ms {r.flagged?' /  Slow':''} {r.score!=null?'  /  score '+r.score.toFixed(3):''}  /  {r.note}</div>)}</div></section>}
 </>
}
function Archive(){
 const [stats,setStats]=useState<Stats|null>(null),[error,setError]=useState(''),[group,setGroup]=useState('')
 useEffect(()=>{request('traces').then(setStats).catch(e=>setError(String(e)))},[])
 if(!stats)return <p>{error||'Loading archive...'}</p>
 const rows=stats.groups.filter(r=>!group||group===r.group).sort((a,b)=>b.flags-a.flags)
 return <><div className="title"><div><small>PIPELINE OPERATIONS</small><h1>Runtime anomalies</h1><p>WfCommons Pegasus archive  /  independent of your live monitors</p></div><a href="/api/traces?csv=true">Download all scores</a></div>
 <Metrics items={[[ 'Workflow files',Object.values(stats.files).reduce((a,b)=>a+b,0)],['Task runs',stats.total],['Slow outliers',stats.flags]]}/>
 <section><h2>Where did tasks slow down?</h2><p>Each group has its own Isolation Forest. A positive anomaly score and a duration above twice the median trigger a review. These are statistical signals, not confirmed failures.</p>
 <label>Workflow<select value={group} onChange={e=>setGroup(e.target.value)}><option value="">All workflows</option>{Object.keys(stats.files).map(k=><option key={k}>{k}</option>)}</select></label>
 <div className="scroll"><table><thead><tr><th>Task group</th><th>Runs</th><th>Median</th><th>Slow</th><th>Longest run</th></tr></thead>
 <tbody>{rows.map(r=><tr key={r.group+r.category}><td><b>{r.category}</b><p>{r.group}</p></td><td>{number(r.count)}</td><td>{r.median.toFixed(3)} s</td><td><b>{number(r.flags)}</b> <span className="percent">{(100*r.flags/r.count).toFixed(1)}%</span><div className="bar"><div style={{width:100*r.flags/r.count+'%'}}/></div></td><td><details><summary>{r.example[2].toFixed(3)} s</summary>{r.example[0]} / {r.example[1]}</details></td></tr>)}</tbody></table></div>
 <p>Archive totals above cover all workflows. Filter changes the table only.</p></section></>
}
type ShopEvent={id:number;job:number;tick:number;at_time:string;ms:number;status:string;detail:string;transition:string}
type ShopRun={id:number;speed:number;state:string;elapsed:number;started:string;report:string;imported:number;cleaned:number;stock:number;revenue:number;repeat_demo:boolean}
type ShopData={run?:ShopRun;runs:ShopRun[];periods:number[];names:string[];inputs:number[][];events:ShopEvent[]}
function Shop(){
 const [data,setData]=useState<ShopData|null>(null)
 const [speed,setSpeed]=useState(10),[repeat,setRepeat]=useState(false)
 const [error,setError]=useState(''),[busy,setBusy]=useState(false)
 const [selected,setSelected]=useState(''),[only,setOnly]=useState(true)
 const seq=useRef(0)
 async function update(action=''){
  const id=++seq.current
  try{
   if(action)setBusy(true)
   const result:ShopData=await request('shop'+(action?'/'+action:selected?'?id='+selected:''),
       action==='start'?{speed,repeat}:action?{}:undefined)
   if(id!==seq.current)return
   if(action)setSelected('')
   setError('');setData(result)
  }catch(e){if(id===seq.current)setError(String(e))}
  finally{if(action)setBusy(false)}
 }
 useEffect(()=>{
   if(busy)return
   void update()
   const timer=setInterval(()=>void update(),850)
   return ()=>clearInterval(timer)
 },[selected,busy])
 const run=data?.run,events=data?.events||[]
 const running=data?.runs[0]?.state==='Running'
 const jobs=data?.names.map((_,i)=>events.find(e=>e.job===i))||[]
 const open=jobs.filter(e=>e && e.status!=='Healthy').length
 const recoveries=events.filter(e=>e.transition==='Recovered').length
 const finished=run?.state==='Finished'
 const description=!run?'Five scheduled jobs process a fictional store. No external orders are changed.':
   run.state==='Stopped'?'Stopped by the operator. Previous results are preserved.':
   finished&&!open?'Recovered. The report now includes the corrected order.':
   jobs[0]?.status==='Failed'?'Import failed. The last good data is safe. Dependent jobs will wait.':
   jobs[3]?.status==='Slow'?'Revenue is slow. Its next scheduled query will check recovery.':
   open?'The source is back. Waiting for the dependent jobs to catch up.':
   'Processing the shop feed. The scheduler runs even if you close this tab.'
 return <div className="shop">
 <div className="title"><div><small>OPERATIONS LAB / E-COMMERCE</small><h1>Order pipeline</h1><p>Follow a batch from checkout to the management report.</p></div>
 {run&&<button className="light" onClick={()=>download(data)}><Download/>Export run</button>}</div>
 <section className="console">
 <div className="row">
 {running?<><button disabled={busy} className="stop" onClick={()=>update('stop')}>Stop schedule</button>
 <b>Scheduler active</b></>:<>
 <button disabled={busy||!data} onClick={()=>update('start')}><Play/>Start demo</button>
 <select aria-label="Schedule" value={speed} onChange={e=>setSpeed(+e.target.value)}><option value={10}>Interview / 36 seconds</option><option value={1}>Real time / 6 minutes</option></select>
 <label className="loop"><input type="checkbox" checked={repeat} onChange={e=>setRepeat(e.target.checked)}/> Repeat until stopped</label></>}
 {!!data?.runs.length&&<select aria-label="Run history" value={selected} onChange={e=>setSelected(e.target.value)}>
 <option value="">Latest run</option>{data.runs.map(r=><option key={r.id} value={r.id}>#{r.id} / {stamp(r.started)}</option>)}</select>}
 </div>
 {error&&<p role="alert">{error}</p>}
 {run&&<><div className="progress"><div style={{width:(run.elapsed/3.6)+'%'}}/></div>
 <div className="row"><b>Run #{run.id} / {run.state}</b><span>{Math.floor(run.elapsed/run.speed)} of {360/run.speed}s</span>
 <span>{open} warnings</span><span><RefreshCw/>{recoveries} recoveries</span></div></>}
 <p className={open?'warning':'hint'} role="status">{description}</p>
 </section>
 {data&&<div className="shopgrid"><section><h2><Activity/>Live jobs</h2><p>Execution history runs left to right. Only successful writes replace saved output.</p>
 {data.names.map((n,i)=>{
 const e=jobs[i]
 return <div className="job" key={n}><div className="row"><b><em>{String(i+1).padStart(2,'0')}</em>{n}</b><span>Every {data.periods[i]/(run?.speed||speed)}s</span><strong className={'chip '+(e?.status||'')}>{e?.status||'Waiting'}</strong></div>
 <p>{e?e.detail:(data.inputs[i].map(p=>data.names[p]).join(' + ')||'Local CSV feed')}</p>
 <div className="ticks" aria-label={n+' execution history'}>{events.filter(x=>x.job===i).reverse().map(x=><div key={x.id} className={x.status} title={stamp(x.at_time)+' · '+x.status+' · '+x.ms+' ms'} />)}</div></div>})}
 </section>
 <div><section className="published"><small>LAST PUBLISHED REPORT</small>
 <h2>{run?.report||'Waiting for first batch'}</h2><p>{run?.imported||0} imported / {run?.cleaned||0} validated</p></section>
 <section><h2><History/>Incident timeline</h2>
 <label className="loop"><input type="checkbox" checked={!only} onChange={e=>setOnly(!e.target.checked)}/> Show every execution</label>
 <div className="timeline">{events.filter(e=>!only||e.transition||e.status!=='Healthy').map(e=>
 <div className="entry" key={e.id}><small>{new Date(e.at_time).toLocaleTimeString()} / {e.ms} ms</small>
 <div><b>{data.names[e.job]}</b> <strong className={'chip '+e.status}>{e.transition==='Recovered'?'Recovered':e.status}</strong></div><p>{e.detail}</p></div>)}
 {!events.some(e=>!only||e.transition)&&<p>Watch for a duplicate order, a missing file and a slow query. Recovery checks are automatic.</p>}</div></section></div>
 </div>}
 <details><summary>What is running?</summary><p>Spring schedules PostgreSQL imports, validation, stock updates, sales aggregation and reporting. Synthetic CSV inputs deliberately change on a timer. Inventory and revenue require clean orders. Both feed the report. A query above 500 ms raises a slow alert here, independently of the archive ML model. The application must stay running. Stopping a run preserves its history.</p></details></div>
}

function App(){
 const [ws,setWs]=useState<Workspace|null>(null),[key,setKey]=useState(''),[error,setError]=useState('')
 const [tab,setTab]=useState('Impact map'),[root,setRoot]=useState('raw.orders')
 const epoch=useRef(0)
 const [ready,setReady]=useState(false)
 async function refresh(){
  const id=epoch.current
  const data=await request('workspace')
  if(id===epoch.current){setWs(data);setError('')}
 }
 function clear(){epoch.current++;setWs(null);setKey('');setError('');setTab('Impact map')}
 useEffect(()=>{window.addEventListener('signedout',clear);refresh().catch(()=>{}).finally(()=>setReady(true));return ()=>window.removeEventListener('signedout',clear)},[])
 useEffect(()=>{if(!ws)return;const id=setInterval(()=>refresh().catch(()=>setError('Connection lost. Retrying...')),5000);return ()=>clearInterval(id)},[!!ws])
 async function login(){
   try{await request('login',{key});setKey('');await refresh()}catch(e){setError(String(e))}
 }
 if(!ready)return <main>Connecting to PipelineIQ...</main>
 return <><header><nav><strong><Workflow size={32}/>PipelineIQ</strong>
 {ws&&<><small>Workspace</small>{['Impact map','Monitors','Anomalies','Shop demo'].map((n,i)=><button className={tab===n?'selected':''} key={n} onClick={()=>setTab(n)}>{[<Route/>,<Activity/>,<ChartNoAxesCombined/>,<ShoppingBag/>][i]}{n}</button>)}<div className="local"><Radio/> Local workspace</div><button onClick={async()=>{await request('logout',{});clear()}}><LogOut/>Sign out</button></>}</nav></header>
 <main>{error&&<p role="alert">{error}</p>}{!ws?<section className="login"><small>LOCAL WORKSPACE</small><h1>Investigate a pipeline</h1><p>Enter the private owner key shown in the Run.bat terminal.</p><form onSubmit={e=>{e.preventDefault();void login()}}><label>Owner key<input type="password" required autoComplete="current-password" value={key} onChange={e=>setKey(e.target.value)}/></label><button>Sign in</button></form></section>:
 tab==='Shop demo'?<Shop/>:tab==='Impact map'?<Trace ws={ws} start={root} refresh={refresh}/>:tab==='Monitors'?<Monitor ws={ws} refresh={refresh} select={n=>{setRoot(n);setTab('Impact map')}}/>:<Archive/>}</main></>
}
createRoot(document.getElementById('root')!).render(<App/>)
