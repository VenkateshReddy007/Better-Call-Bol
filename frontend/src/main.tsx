import { AudioLines, ExternalLink, MessageSquareText, Wifi, WifiOff } from "lucide-react";
import { createRoot } from "react-dom/client";
import { Decision, Evidence, Events, OrderTicket, stateLabel } from "./Board";
import { Presenter } from "./Presenter";
import { useCase } from "./useCase";
import { useVoice } from "./useVoice";
import "./styles.css";

function App() {
  const { data, connection, refresh } = useCase();
  const voice = useVoice(refresh);
  const projector = location.pathname === "/projector";
  const liveRole = voice.voice.state === "active" ? voice.voice.role : undefined;
  return <>
    <a className="skip-link" href="#case">Skip to case</a>
    <header className="masthead">
      <div className="shell masthead-inner">
        <a className="brand" href={projector ? "/projector" : "/"} aria-label="Better Call BOL home">
          <span className="brand-icon"><MessageSquareText size={23} strokeWidth={2.1} /></span>
          <span><strong>Better Call <b>BOL</b></strong><small>Three sides. One resolution.</small></span>
        </a>
        <div className="masthead-actions">
          <span className={`connection ${connection}`} role="status">
            {connection === "offline" ? <WifiOff size={16} /> : <Wifi size={16} />}
            {connection === "connected" ? "Data connected" : connection === "offline" ? "Disconnected" : "Connecting"}
          </span>
          {projector ? <span className="projector-link">Read-only display</span> : <>
            <a className="projector-link" href="/projector" target="_blank" rel="noreferrer">
              Projector <ExternalLink size={14} />
            </a>
            <a className="presenter-link" href="#presenter">Presenter ↓</a>
          </>}
        </div>
      </div>
    </header>
    <main className="shell content" id="case">
      {data ? <>
        <div className="case-strip">
          <div className="case-identity"><span className="eyebrow">Live case</span>
            <strong>{data.order_id}</strong>
            <span className={`pill ${data.state === "RESOLVED" ? "green" : data.state === "REVIEW" || data.state === "CLARIFICATION" ? "warning" : "neutral"}`}>
              {stateLabel(data.state)}
            </span>
            <span className="dataset">Synthetic order</span>
            {liveRole && <span className="pill green"><AudioLines size={14} /> Live voice</span>}
          </div>
          <dl className="clocks">
            <div><dt>Demo time · IST</dt><dd>{data.demo_time}</dd></div>
            <div><dt>Customer deadline</dt><dd>{data.deadline ?? "Pending"}{data.deadline && !data.deadline_confirmed && <small> · tentative</small>}</dd></div>
          </dl>
        </div>
        {connection === "offline" && <div className="offline-notice" role="alert">Showing the last verified case. Settlement controls are paused.</div>}
        <div className="board">
          <div className="main-column">
            <Decision data={data} />
            <Evidence data={data} activeRole={liveRole} />
            <Events data={data} />
          </div>
          <aside className="right-column" aria-label={projector ? "Order summary" : "Order and presenter"}>
            <OrderTicket data={data} />
            {!projector && <Presenter key={data.run_id} data={data} offline={connection !== "connected"} refresh={refresh} voice={voice} />}
          </aside>
        </div>
        <footer>Better Call BOL <span>·</span> Order and payment actions are simulated.</footer>
      </> : <section className="card initial" role="status">
        <h1>{connection === "offline" ? "Case unavailable" : "Opening the case"}</h1>
        <p>{connection === "offline" ? "Waiting for the local backend to reconnect." : "Connecting to order BOL-104…"}</p>
        {connection === "offline" && <button className="button outline" onClick={() => void refresh()}>Retry connection</button>}
      </section>}
    </main>
  </>;
}

createRoot(document.getElementById("root")!).render(<App />);
