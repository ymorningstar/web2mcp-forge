import { useState } from "react";
interface Param { name:string; location:string; required:boolean }
interface Endpoint { name:string; method:string; path:string; description:string; source:string; params:Param[]; response_schema:object }
interface Result { title:string; url:string; mode:string; status:string; note:string; captured:number; endpoints:Endpoint[]; openapi:object; mcp_preview:string; cached:boolean; verification:boolean }
export default function App(){
  const [url,setUrl]=useState("https://example.com/feed.xml");
  const [result,setResult]=useState<Result|null>(null);
  const [tab,setTab]=useState<"endpoints"|"openapi"|"mcp">("endpoints");
  const [busy,setBusy]=useState(false); const [error,setError]=useState<string|null>(null);
  async function discover(){
    setBusy(true); setError(null);
    try{
      const response=await fetch("/api/discover",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({url,mode:"auto"})});
      const data=await response.json(); if(!response.ok) throw new Error(data.detail||"discovery failed");
      setResult(data);
    }catch(cause){setError((cause as Error).message)}finally{setBusy(false)}
  }
  async function exportBundle(){
    if(!result) return; setBusy(true);
    try{
      const response=await fetch("/api/export",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({url:result.url})});
      const data=await response.json(); if(!response.ok) throw new Error(data.detail||"export failed");
      window.location.href=data.download;
    }catch(cause){setError((cause as Error).message)}finally{setBusy(false)}
  }
  return <div className="app">
    <header><div className="brand"><span>W2M</span> web2mcp<em>forge</em></div><div className="tag">authorized surfaces only · no CAPTCHA bypass</div></header>
    <main>
      <section className="hero">
        <p className="eyebrow">Schema Studio</p>
        <h1>Turn a feed or site into a<br/><em>typed MCP server.</em></h1>
        <p className="lede">Discover public OpenAPI, RSS, and authorized XHR calls. Review every endpoint and schema. Export OpenAPI 3.1, FastMCP source, and a client config in one bundle.</p>
        <div className="url-row"><input value={url} onChange={e=>setUrl(e.target.value)} onKeyDown={e=>e.key==="Enter"&&discover()} placeholder="https://docs.example.com/openapi.json"/><button onClick={discover} disabled={busy}>{busy?"Forging…":"Discover"}</button></div>
        <div className="chips"><button onClick={()=>setUrl("http://127.0.0.1:8090/demo/feed.xml")}>RSS example</button><button onClick={()=>setUrl("http://127.0.0.1:8090/demo/openapi.json")}>OpenAPI example</button><button onClick={()=>setUrl("http://127.0.0.1:8081/")}>Authorized XHR page</button></div>
        {error&&<p className="error">{error}</p>}
      </section>
      {result&&<section className="result">
        <div className="result-head"><div><span className="pill">{result.mode}</span><span className="pill">{result.status}</span>{result.cached&&<span className="pill">cached</span>}<h2>{result.title}</h2><small>{result.url} · {result.endpoints.length} endpoints · {result.captured} captured</small></div><button className="secondary" onClick={exportBundle}>Export bundle ↓</button></div>
        {result.note&&<p className="note">{result.note}</p>}
        <div className="tabs"><button className={tab==="endpoints"?"active":""} onClick={()=>setTab("endpoints")}>Endpoints {result.endpoints.length}</button><button className={tab==="openapi"?"active":""} onClick={()=>setTab("openapi")}>OpenAPI 3.1</button><button className={tab==="mcp"?"active":""} onClick={()=>setTab("mcp")}>FastMCP preview</button></div>
        {tab==="endpoints"&&<div className="endpoint-grid">{result.endpoints.map(endpoint=><article key={endpoint.name}><header><span className={`method ${endpoint.method.toLowerCase()}`}>{endpoint.method}</span><code>{endpoint.path}</code><span className="source">{endpoint.source}</span></header><h3>{endpoint.name}</h3><p>{endpoint.description}</p>{endpoint.params.length>0&&<ul>{endpoint.params.map(param=><li key={param.name}><code>{param.name}</code> · {param.location}{param.required?" · required":""}</li>)}</ul>}<details><summary>Response schema</summary><pre>{JSON.stringify(endpoint.response_schema,null,2)}</pre></details></article>)}</div>}
        {tab==="openapi"&&<pre className="code">{JSON.stringify(result.openapi,null,2)}</pre>}
        {tab==="mcp"&&<pre className="code">{result.mcp_preview}</pre>}
      </section>}
      <section className="compliance"><div><p className="eyebrow">Human checkpoint</p><h2>Login, 2FA, or a CAPTCHA belongs to a person.</h2></div><p>If a wall is detected the API returns <code>BLOCKED_BY_VERIFICATION</code>. A visible authorized session can be completed by the operator, then resumed. This tool ships no CAPTCHA solver, stealth plugin, or anti-bot evasion path.</p></section>
    </main>
    <footer>web2mcp-forge · OpenAPI 3.1 + FastMCP · local</footer>
  </div>
}
