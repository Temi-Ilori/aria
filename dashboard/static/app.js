const $ = (id) => document.getElementById(id);

function fmtUSD(n){
  if(n===null||n===undefined) return "—";
  return "$"+Number(n).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
}
function fmtSigned(n){
  if(n===null||n===undefined) return "—";
  const s = n>=0?"+":"";
  return s+Number(n).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
}
function clock(iso){
  try{return new Date(iso).toLocaleTimeString("en-US",{hour12:false});}
  catch{return "";}
}

function renderEvents(events){
  const feed = $("feed");
  feed.innerHTML = "";
  if(!events.length){ feed.innerHTML = '<div class="row"><span class="d" style="grid-column:1/-1;color:var(--dim)">Waiting for the first tick…</span></div>'; return; }
  for(const e of events){
    let detail = e.detail;
    try{ const o = JSON.parse(e.detail);
      detail = Object.entries(o).map(([k,v])=>`${k}=${v}`).join("  ");
    }catch{}
    const sym = e.symbol ? `<span class="sym">${e.symbol}</span> ` : "";
    const row = document.createElement("div");
    row.className = "row";
    row.innerHTML = `<span class="t">${clock(e.ts)}</span>`+
      `<span class="tag ${e.kind}">${e.kind}</span>`+
      `<span class="d">${sym}${detail}</span>`;
    feed.appendChild(row);
  }
}

function renderPositions(positions){
  const body = $("posbody");
  const syms = Object.keys(positions||{});
  if(!syms.length){ body.innerHTML = '<tr><td colspan="5" class="empty">No open positions.</td></tr>'; return; }
  body.innerHTML = "";
  for(const s of syms){
    const p = positions[s];
    const up = p.unrealized_pl>=0;
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${s}</td><td>${p.qty}</td><td>${fmtUSD(p.avg_entry)}</td>`+
      `<td>${fmtUSD(p.market_value)}</td>`+
      `<td class="${up?'pos-up':'pos-down'}">${fmtSigned(p.unrealized_pl)} `+
      `(${(p.unrealized_plpc*100).toFixed(2)}%)</td>`;
    body.appendChild(tr);
  }
}

function renderRisk(r){
  const list = $("risklist");
  const rows = [
    ["Max position size",(r.max_position_pct*100)+"%"],
    ["Max open positions",r.max_open_positions],
    ["Daily loss kill switch",(r.max_daily_loss_pct*100)+"%"],
    ["Order size",(r.order_notional_pct*100)+"%"],
    ["Shorting",r.allow_shorting?"enabled":"disabled"],
  ];
  list.innerHTML = rows.map(([k,v])=>`<li><span class="k">${k}</span><span class="v">${v}</span></li>`).join("");
}

function pct(x){ return x===null||x===undefined ? "—" : (x*100).toFixed(1)+"%"; }

function renderBacktests(rows){
  const body = $("btbody");
  if(!rows.length){ body.innerHTML = '<tr><td colspan="7" class="empty">No backtests yet.</td></tr>'; return; }
  body.innerHTML = rows.map(r=>`<tr><td>${r.run_id.slice(0,8)}</td><td>${r.strategy}</td>`+
    `<td>${r.symbol}</td><td>${pct(r.total_return)}</td><td>${pct(r.buy_hold_return)}</td>`+
    `<td>${pct(r.max_drawdown)}</td><td>${r.num_trades}</td></tr>`).join("");
}

async function refreshSlow(){
  try{
    const j = await (await fetch("/api/journal")).json();
    $("journalday").textContent = j.day || "";
    $("journal").textContent = j.markdown || "No journal yet.";
    renderBacktests(await (await fetch("/api/backtests")).json());
  }catch(e){}
}

function banner(msg, isErr){
  const b = $("banner");
  if(!msg){ b.classList.add("hidden"); return; }
  b.textContent = msg;
  b.className = "banner"+(isErr?" err":"");
}

async function refresh(){
  try{
    const r = await fetch("/api/state");
    const s = await r.json();

    $("mode").textContent = (s.mode || "—") +
      (s.market_open===false ? " · market closed" : s.market_open ? " · market open" : "");
    const dot = $("livedot");
    dot.className = "dot " + (s.last_tick_ok===false ? "dead" : s.last_tick_ok ? "live" : "");
    $("lastrun").textContent = "last run " + (s.last_tick_at ? new Date(s.last_tick_at).toLocaleString() : "—");
    banner(s.last_tick_ok===false ? "Last trader run failed. Check the trader logs." : "", true);

    $("equity").textContent = fmtUSD(s.account?.equity);
    const pl = $("daypl");
    if(s.day_pl!==null && s.day_pl!==undefined){
      const up = s.day_pl>=0;
      pl.textContent = `today ${fmtSigned(s.day_pl)} (${s.day_pl_pct?.toFixed(2)}%)`;
      pl.className = "pl "+(up?"up":"down");
    } else { pl.textContent="today —"; pl.className="pl"; }

    $("acctmeta").textContent = s.account?.cash!==undefined
      ? `cash ${fmtUSD(s.account.cash)}   ·   buying power ${fmtUSD(s.account.buying_power)}   ·   ${s.symbols.join(" ")}`
      : "";

    renderPositions(s.positions);
    renderRisk(s.risk);
    renderEvents(s.events);
  }catch(e){
    banner("Dashboard can't reach the server.", true);
  }
}

refresh();
refreshSlow();
setInterval(refresh, 5000);
setInterval(refreshSlow, 60000);
