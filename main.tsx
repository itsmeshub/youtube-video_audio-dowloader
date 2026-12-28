import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { motion } from "framer-motion";
import {
  Gauge,
  Pause,
  Play,
  FolderOpen,
  Info,
  Film,
  Video as Camera,
  X,
  AudioLines,
  House,
  History,
  Settings,
  Sun,
  Moon,
  Link2,
  Clipboard,
  ArrowRight,
  Download,
  Trash2,
  Copy,
  ShieldCheck,
  Check,
  Plus,
  Music2,
} from "lucide-react";
import axios from "axios";
import "@fontsource-variable/inter";
import "./style.css";
const api = axios.create({ baseURL: "/api" });
const formats = ["Original", "MP3", "WAV", "M4A", "AAC", "FLAC", "OPUS"];
const desc = [
  "No conversion",
  "Universal",
  "PCM audio",
  "AAC in MP4",
  "Raw AAC",
  "Lossless encode",
  "Compact",
];
const size = (n: number) =>
  n
    ? n > 1048576
      ? (n / 1048576).toFixed(2) + " MB"
      : Math.ceil(n / 1024) + " KB"
    : "—";
import { duration, qualityGroups, qualityName, supports } from "./display.js";
const file = (id: string) => "/api/download/file/" + id;
const end = ["Ready", "Cancelled", "Failed"];
function App() {
  const [s, S] = useState<any>(),
    [o, O] = useState<any>(),
    [page, P] = useState(0),
    [url, U] = useState(""),
    [v, V] = useState<any>(),
    [busy, B] = useState(false),
    [jobs, J] = useState<any[]>([]),
    [rows, R] = useState<any[]>([]),
    [q, Q] = useState(""),
    [filter, F] = useState("All"),
    [msg, M] = useState("");
  const [mode, Mode] = useState("Video"),
    [container, C] = useState("Original"),
    [stream, T] = useState("best"),
    [codec, K] = useState("Source"),
    [kind, H] = useState("Any media"),
    [sort, A] = useState("Newest"),
    [res, L] = useState("Any resolution");
  const videos: any[] = v?.videos || [];
  const suitable = videos.filter(
    (x) => codec === "Source" || x.family === codec,
  );
  const [manual, setManual] = useState("");
  const groups: any[][] = qualityGroups(suitable);
  const group =
    groups.find((g) => g[0].format_id === stream) || groups[0] || [];
  const containers = ["Original", "MP4", "WebM", "MKV"].filter((c) =>
    group.some((x) => supports(x, c)),
  );
  const matches = group.filter((x) => supports(x, container));
  const chosen =
    matches.find((x) => x.format_id === manual) ||
    (container === "MP4" && matches.find((x) => x.family === "h264")) ||
    matches[0];
  const audio =
    v?.formats?.find((a: any) =>
      container === "MP4"
        ? /^(mp4a|aac)/.test(a.acodec)
        : container === "WebM"
          ? a.acodec === "opus"
          : false,
    ) || v?.formats?.[0];
  const estimate = (x: any) => x?.filesize || x?.filesize_approx;
  const label = (x: any) =>
    [
      x.height + "p",
      x.fps && x.fps + " FPS",
      x.dynamic_range,
      x.vcodec,
      x.ext,
      estimate(x) && "~" + size(estimate(x)),
    ]
      .filter(Boolean)
      .join(" · ");
  function reset() {
    setManual("");
    T("best");
    K("Source");
    C("Original");
  }
  function err(e: any) {
    let d = e.response?.data?.detail;
    M(
      typeof d === "string"
        ? d
        : d?.[0]?.msg || "Cannot reach AudioExtract. Check the local server.",
    );
  }
  useEffect(() => {
    api
      .get("/settings")
      .then((r) => {
        let initial = r.data.managed
          ? {
              ...r.data,
              ...JSON.parse(localStorage.getItem("preferences") || "{}"),
            }
          : r.data;
        S(initial);
        O(initial);
      })
      .catch(err);
  }, []);
  useEffect(() => {
    let t = setTimeout(() => M(""), 5000);
    return () => clearTimeout(t);
  }, [msg]);
  function refresh() {
    api
      .get("/history")
      .then((r) => R(r.data))
      .catch(err);
  }
  useEffect(() => {
    if (page === 1) refresh();
  }, [page]);
  useEffect(() => {
    document.documentElement.className = s?.theme || "dark";
  }, [s?.theme]);
  async function save(x: any) {
    try {
      if (s.managed) {
        localStorage.setItem("preferences", JSON.stringify(x));
        S(x);
        O(x);
        M("Preferences saved");
        return;
      }
      let r = await api.put("/settings", x);
      S(r.data);
      O(r.data);
      M("Preferences saved");
    } catch (e) {
      err(e);
    }
  }
  async function fetchInfo() {
    B(true);
    V(null);
    try {
      let r = await api.post("/video/info", { url });
      reset();
      if (!r.data.videos.length) Mode("Audio");
      V({ ...r.data, url });
    } catch (e) {
      err(e);
    } finally {
      B(false);
    }
  }
  const [tab, Tab] = useState("All");
  const [visible, Visible] = useState<string[]>([]);
  const [disconnected, offline] = useState(false);
  const saves = React.useRef(new Set<string>());
  const poll = React.useRef(0);
  async function updateJobs() {
    const n = ++poll.current;
    try {
      const { data } = await api.get("/download/jobs", { timeout: 6000 });
      if (n !== poll.current) return;
      offline(false);
      for (const j of data)
        if (end.includes(j.stage) && saves.current.delete(j.id)) {
          refresh();
          M(j.error || j.stage);
          if (j.stage === "Ready" && s.auto) location.assign(file(j.id));
        }
      J((old) =>
        data.map((j: any) => ({
          ...j,
          saved: old.find((x) => x.id === j.id)?.saved,
        })),
      );
    } catch {
      offline(true);
    }
  }
  useEffect(() => {
    if (!s) return;
    let alive = true,
      t: number;
    async function cycle() {
      await updateJobs();
      if (alive)
        t = window.setTimeout(cycle, page === 4 || visible.length ? 500 : 2500);
    }
    cycle();
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [s?.auto, page, visible]);
  async function action(kind: string, id?: string) {
    try {
      await api.post(
        id
          ? "/download/manage/" + kind + "/" + id
          : kind === "folder"
            ? "/download/folder"
            : "/download/bulk/" + kind,
      );
      if (id && (kind === "resume" || kind === "retry")) saves.current.add(id);
      if (!id && kind !== "folder") Tab("All");
      await updateJobs();
    } catch (e) {
      err(e);
    }
  }
  async function start(retry?: any) {
    B(true);
    try {
      const payload = retry || {
        ...o,
        url: v.url,
        mode,
        container,
        stream: mode === "Audio" ? "best" : chosen.format_id,
      };
      let { data: j } = await api.post("/download/start", payload);
      saves.current.add(j.id);
      Visible((old) => [j.id, ...old]);
      J((old) => [j, ...old.filter((x) => x.id !== j.id)]);
      V(null);
      U("");
    } catch (e) {
      err(e);
    } finally {
      B(false);
    }
  }
  if (!s)
    return <main role="status">{msg || "Connecting to AudioExtract…"}</main>;
  const select = (
    name: string,
    k: string,
    list: any[],
    unit = "",
    settings = false,
  ) => {
    let x = settings ? s : o,
      set = settings ? S : O;
    return (
      <label>
        {name}
        <select
          value={x[k]}
          onChange={(e) =>
            set({
              ...x,
              [k]: typeof x[k] === "number" ? +e.target.value : e.target.value,
            })
          }
        >
          {list.map((n) => (
            <option key={n} value={n}>
              {n === 0 && k === "rate" ? "Source" : n + unit}
            </option>
          ))}
        </select>
      </label>
    );
  };
  const quality = (all = false) => (
    <div className="flex gap-4 flex-wrap">
      {(all || o.format === "MP3") &&
        select("MP3 bitrate", "bitrate", [128, 192, 256, 320], " kbps", all)}
      {(all || o.format === "WAV") && (
        <>
          {select("WAV depth", "depth", [16, 24], "-bit PCM", all)}
          {select("Sample rate", "rate", [0, 44100, 48000], " Hz", all)}
        </>
      )}
    </div>
  );
  const filtered = rows
    .filter(
      (x) =>
        (kind === "Any media" || x.mode === kind) &&
        (res === "Any resolution" || String(x.resolution) === res) &&
        x.title.toLowerCase().includes(q.toLowerCase()) &&
        (filter === "All" || x.format === filter),
    )
    .sort((a, b) =>
      sort === "Largest"
        ? b.size - a.size
        : sort === "Title"
          ? a.title.localeCompare(b.title)
          : sort === "Oldest"
            ? a.date.localeCompare(b.date)
            : b.date.localeCompare(a.date),
    );
  async function remove(id = "") {
    if (
      !confirm(
        "Remove " +
          (id ? "this record" : "all history") +
          "? Saved files will stay on disk.",
      )
    )
      return;
    try {
      await api.delete("/history" + (id ? "/" + id : ""));
      refresh();
      J((old) => old.filter((x) => x.stage !== "Ready" || (id && x.id !== id)));
    } catch (e) {
      err(e);
    }
  }
  function category(j: any) {
    return (
      (
        {
          Ready: "Completed",
          Paused: "Paused",
          Queued: "Queued",
          Failed: "Failed",
          Cancelled: "Cancelled",
        } as Record<string, string>
      )[j.stage] || "Active"
    );
  }
  const shown = jobs.filter((j) => tab === "All" || category(j) === tab);
  function card(j: any) {
    return (
      <article className="transfer" key={j.id}>
        <div className="flex gap-3 items-center">
          {j.thumbnail && <img alt="" loading="lazy" src={j.thumbnail} />}
          <div className="min-w-0">
            <h3>{j.title || j.format}</h3>
            <p>
              {j.mode} · {j.format} {j.resolution && "· " + j.resolution + "p"}{" "}
              · {j.stage}
            </p>
          </div>
        </div>
        {j.error && <p role="alert">{j.error}</p>}
        {j.notice && (j.stage === "Ready" || !end.includes(j.stage)) && (
          <p>{j.notice}</p>
        )}
        {j.processing != null && !end.includes(j.stage) && (
          <progress max="100" value={j.processing} />
        )}
        {j.stage === "Failed" && (
          <button onClick={() => action("retry", j.id)}>Retry</button>
        )}
        {(["DOWNLOADING", "PAUSED", "RECONNECTING", "PAUSING"].includes(
          j.state,
        ) ||
          j.stage.startsWith("Downloading")) && (
          <>
            {(j.stage.startsWith("Downloading") || j.percent != null) && (
              <progress max="100" value={j.percent ?? undefined} />
            )}
            <p>
              {j.percent != null ? j.percent.toFixed(1) + "% · " : ""}
              {size(j.bytes)} / {size(j.total)}{" "}
              {j.state === "DOWNLOADING" && (
                <>
                  · {size(j.speed)}/s · ETA {duration(j.eta)}
                </>
              )}{" "}
              {j.priority && " · " + j.priority + " priority"}
            </p>
          </>
        )}
        <div className="flex flex-wrap gap-2 mt-2">
          {["QUEUED", "DOWNLOADING", "RECONNECTING"].includes(j.state) && (
            <button onClick={() => action("pause", j.id)}>
              <Pause />
              Pause
            </button>
          )}
          {j.stage === "Paused" && (
            <button className="primary" onClick={() => action("resume", j.id)}>
              <Play />
              Resume
            </button>
          )}
          {end.includes(j.stage) ? (
            <button onClick={() => action("remove", j.id)}>
              <Trash2 />
              Remove
            </button>
          ) : (
            <button onClick={() => action("cancel", j.id)}>Cancel</button>
          )}
        </div>
        {end.includes(j.stage) && (
          <>
            {j.stage === "Ready" && (
              <>
                <p>
                  {j.name} · {size(j.size)} · {j.codec} · ~{j.bitrate} kbps
                </p>{" "}
                {j.mode === "Audio" ? (
                  <audio
                    controls
                    preload="none"
                    src={file(j.id) + "?preview=true"}
                  />
                ) : (
                  <video
                    preload="none"
                    className="w-full max-h-96 my-3"
                    controls
                    src={file(j.id) + "?preview=true"}
                  />
                )}
                <div className="flex flex-wrap gap-2">
                  <a
                    className="primary"
                    download
                    href={file(j.id)}
                    onClick={() =>
                      J((old) =>
                        old.map((x) =>
                          x.id === j.id ? { ...x, saved: true } : x,
                        ),
                      )
                    }
                  >
                    <Download />
                    {j.saved ? "Download Again" : "Download " + j.mode}
                  </a>
                  <button
                    onClick={() =>
                      navigator.clipboard
                        .writeText(j.title)
                        .then(() => M("Title copied"))
                        .catch(() => M("Clipboard unavailable"))
                    }
                  >
                    <Copy />
                    Copy Video Title
                  </button>
                </div>
              </>
            )}
            <button
              onClick={() => {
                Visible((old) => old.filter((id) => id !== j.id));
                P(0);
                U("");
                V(null);
                O(s);
                window.scrollTo(0, 0);
              }}
            >
              <Plus />
              Start New Download
            </button>
          </>
        )}
      </article>
    );
  }
  return (
    <>
      <header>
        <nav>
          <strong>
            <i>
              <AudioLines />
            </i>
            AudioExtract
          </strong>
          <div className="tabs">
            {[House, History, Settings, Info, Gauge].map((Icon, n) => (
              <button
                key={n}
                className={page === n ? "active" : ""}
                onClick={() => P(n)}
              >
                <Icon />
                {
                  [
                    "Home",
                    "Download History",
                    "Settings",
                    "About",
                    "Download Manager",
                  ][n]
                }
              </button>
            ))}
          </div>
          <button
            aria-label="Toggle theme"
            onClick={() =>
              save({ ...s, theme: s.theme === "dark" ? "light" : "dark" })
            }
          >
            {s.theme === "dark" ? <Sun /> : <Moon />}
          </button>
        </nav>
      </header>
      <main>
        {disconnected && (
          <p role="status">Connection lost. Reconnecting to the manager…</p>
        )}
        <motion.div
          key={page}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
        >
          {page === 0 ? (
            <>
              <section>
                <div className="wave" aria-hidden>
                  {Array.from({ length: 83 }, (_, n) => (
                    <b
                      key={n}
                      style={{
                        height:
                          4 +
                          (1 - Math.abs(n - 41) / 42) *
                            (16 + 55 * Math.pow(Math.cos(n * 0.32 - 13), 2)) *
                            (0.45 + 0.55 * Math.abs(Math.sin(n * 14))),
                        opacity: 1 - Math.abs(n - 41) / 44,
                      }}
                    />
                  ))}
                </div>
                <h1>
                  Your media. <em>Your way.</em>
                </h1>
                <p>Download video and audio in the best available quality.</p>
              </section>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  fetchInfo();
                }}
              >
                <Link2 />
                <input
                  aria-label="YouTube URL"
                  required
                  disabled={busy}
                  placeholder="Paste a YouTube link here…"
                  value={url}
                  onChange={(e) => {
                    U(e.target.value);
                    V(null);
                  }}
                />
                {url && (
                  <button
                    type="button"
                    aria-label="Clear URL"
                    disabled={busy}
                    onClick={() => {
                      U("");
                      V(null);
                    }}
                  >
                    <X />
                  </button>
                )}
                <button
                  type="button"
                  aria-label="Paste from clipboard"
                  disabled={busy}
                  onClick={async () => {
                    try {
                      U(await navigator.clipboard.readText());
                      V(null);
                    } catch {
                      M("Use Ctrl + V to paste your link.");
                    }
                  }}
                >
                  <Clipboard />
                  Paste
                </button>
                <button className="primary" disabled={busy}>
                  Fetch Media
                  <ArrowRight />
                </button>
              </form>
              {busy && !v && (
                <article className="animate-pulse">
                  Fetching media details…
                  <div className="h-3 rounded bg-violet-400/20 mt-3" />
                </article>
              )}
              {v && (
                <article>
                  <div className="flex gap-4 items-center">
                    <img src={v.thumbnail} alt="" />
                    <div>
                      <h3>{v.title}</h3>
                      {v.channel} · {duration(v.duration)}
                    </div>
                  </div>
                  <details>
                    <summary>
                      {v.formats.length} audio streams available
                    </summary>
                    {v.formats.map((x: any, i: number) => (
                      <p key={i}>
                        {x.ext} · {x.acodec} ·{" "}
                        {x.abr
                          ? Math.round(x.abr) + " kbps"
                          : "Unknown bitrate"}{" "}
                        · {size(x.filesize || x.filesize_approx)}
                      </p>
                    ))}
                  </details>
                </article>
              )}
              <div className="modes">
                {[Film, Music2, Camera].map((Icon, i) => {
                  let x = ["Video", "Audio", "Video Only"][i];
                  return (
                    <button
                      key={x}
                      aria-pressed={mode === x}
                      onClick={() => Mode(x)}
                    >
                      <Icon />
                      {x}
                    </button>
                  );
                })}
              </div>
              {mode === "Audio" ? (
                <article>
                  <div className="flex items-center justify-between">
                    <h3>
                      <Music2 />
                      Audio format
                    </h3>
                    <small>
                      {o.format === "Original"
                        ? "Original recommended"
                        : o.format}
                    </small>
                  </div>
                  <div className="formats">
                    {formats.map((x, i) => (
                      <button
                        key={x}
                        className={o.format === x ? "chosen" : ""}
                        onClick={() => O({ ...o, format: x })}
                      >
                        {x}
                        {x === o.format && <Check />}
                        <span>{desc[i]}</span>
                      </button>
                    ))}
                  </div>
                  {quality()}
                  <p>
                    {o.format === "Original"
                      ? "Keeps the best available audio stream without re-encoding."
                      : "Conversion and higher bitrates cannot improve source quality."}
                  </p>
                  {v && (
                    <button
                      className="primary mt-4"
                      disabled={busy}
                      onClick={() => start()}
                    >
                      <Download />
                      Download Audio
                    </button>
                  )}
                </article>
              ) : (
                <article className="videoPanel">
                  <h3>
                    <Film />
                    {mode === "Video"
                      ? "Video with audio"
                      : "Video without audio"}
                  </h3>
                  {!v ? (
                    <p>
                      Fetch a link to see available resolutions, frame rates and
                      formats.
                    </p>
                  ) : !videos.length ? (
                    <p>No supported video streams. Try Audio.</p>
                  ) : (
                    <>
                      <div className="grid gap-4 mt-4 sm:grid-cols-[2fr_1fr]">
                        <label>
                          Video quality
                          <select
                            value={group[0]?.format_id || ""}
                            onChange={(e) => {
                              setManual("");
                              T(e.target.value);
                              C("Original");
                            }}
                          >
                            {groups.map(([x], index) => (
                              <option key={x.format_id} value={x.format_id}>
                                {qualityName(x)}
                                {index === 0 ? " · Best" : ""}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          Output format
                          <select
                            value={container}
                            onChange={(e) => {
                              setManual("");
                              C(e.target.value);
                            }}
                          >
                            {containers.map((x) => (
                              <option key={x} value={x}>
                                {x === "Original" ? "Auto" : x}
                              </option>
                            ))}
                          </select>
                        </label>
                      </div>
                      {chosen && (
                        <div className="qualityHelp">
                          <p>
                            {chosen.height >= 2160
                              ? "Badi screen ke liye. File badi ho sakti hai."
                              : chosen.height >= 1080
                                ? "Laptop aur TV ke liye achhi quality."
                                : chosen.height >= 720
                                  ? "Phone ke liye achhi quality."
                                  : "Kam data aur storage ke liye."}{" "}
                            {chosen.fps >= 50
                              ? "Motion zyada smooth dikhega."
                              : ""}
                          </p>
                          {estimate(chosen) && (
                            <p>
                              {mode === "Video" && audio && !estimate(audio)
                                ? "Video size (audio alag)"
                                : "Approx. file size"}{" "}
                              ·{" "}
                              {size(
                                estimate(chosen) +
                                  (mode === "Video" ? estimate(audio) || 0 : 0),
                              )}
                            </p>
                          )}
                        </div>
                      )}
                      <details>
                        <summary>Advanced options</summary>
                        <label>
                          Source codec
                          <select
                            value={codec}
                            onChange={(e) => {
                              reset();
                              K(e.target.value);
                            }}
                          >
                            {[
                              "Source",
                              ...new Set(videos.map((x) => x.family)),
                            ].map((x) => (
                              <option key={x} value={x}>
                                {x === "hevc"
                                  ? "H.265 / HEVC"
                                  : x === "h264"
                                    ? "H.264"
                                    : x}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          Exact stream
                          <select
                            value={manual}
                            onChange={(e) => setManual(e.target.value)}
                          >
                            <option value="">Auto</option>
                            {matches.map((x) => (
                              <option key={x.format_id} value={x.format_id}>
                                {label(x)} · #{x.format_id}
                              </option>
                            ))}
                          </select>
                        </label>
                        {chosen && (
                          <>
                            <p>{label(chosen)}</p>
                            <p>
                              {mode === "Video Only"
                                ? "Silent output"
                                : audio
                                  ? "Audio source · " +
                                    audio.acodec +
                                    " (available)"
                                  : "Embedded audio if available"}{" "}
                              · Video stream copied
                            </p>
                            <p>
                              {container === "MP4"
                                ? "MP4 uses AAC. Audio is converted if needed. Choose H.264 for compatibility."
                                : container === "WebM"
                                  ? "WebM uses Opus. Audio is converted if needed."
                                  : "Source codecs preserved. Original may use MKV for mixed streams."}
                            </p>
                          </>
                        )}
                      </details>
                      {chosen && (
                        <>
                          <button
                            className="primary mt-4"
                            disabled={busy}
                            onClick={() => start()}
                          >
                            <Download />
                            Download {mode}
                          </button>
                        </>
                      )}
                    </>
                  )}
                </article>
              )}
              {jobs.filter((j) => visible.includes(j.id)).map(card)}
            </>
          ) : page === 4 ? (
            <>
              <h2>Download Manager</h2>
              <div className="transferStats">
                <div>
                  Downloading
                  <strong>
                    {jobs.filter((j) => j.state === "DOWNLOADING").length}
                  </strong>
                </div>
                <div>
                  Current speed
                  <strong>
                    {size(
                      jobs.reduce(
                        (sum, j) =>
                          sum + (j.state === "DOWNLOADING" ? j.speed || 0 : 0),
                        0,
                      ),
                    )}
                    /s
                  </strong>
                </div>
                <div>
                  Completed
                  <strong>
                    {jobs.filter((j) => j.stage === "Ready").length}
                  </strong>
                </div>
              </div>
              <div className="flex flex-wrap gap-2 items-center">
                <button onClick={() => action("pause")}>
                  <Pause />
                  Pause All
                </button>
                <button onClick={() => action("resume")}>
                  <Play />
                  Resume All
                </button>
                {!s.managed && (
                  <button onClick={() => action("folder")}>
                    <FolderOpen />
                    Open Download Folder
                  </button>
                )}
              </div>
              <div className="filters">
                {[
                  "All",
                  "Active",
                  "Paused",
                  "Queued",
                  "Completed",
                  "Failed",
                  "Cancelled",
                ].map((x) => (
                  <button
                    key={x}
                    aria-pressed={tab === x}
                    onClick={() => Tab(x)}
                  >
                    {x}{" "}
                    {x === "All"
                      ? jobs.length
                      : jobs.filter((j) => category(j) === x).length}
                  </button>
                ))}
              </div>
              {shown.length ? (
                shown.map(card)
              ) : (
                <article>
                  <h3>No {tab === "All" ? "" : tab.toLowerCase()} downloads</h3>
                  <button onClick={() => P(0)}>
                    Go to Home <ArrowRight />
                  </button>
                </article>
              )}
            </>
          ) : page === 1 ? (
            <>
              <h2>Download History</h2>
              <div className="flex gap-2 flex-wrap">
                <input
                  className="field"
                  placeholder="Search titles"
                  aria-label="Search titles"
                  value={q}
                  onChange={(e) => Q(e.target.value)}
                />
                <select
                  aria-label="Filter format"
                  value={filter}
                  onChange={(e) => F(e.target.value)}
                >
                  {["All", ...formats, "MP4", "WEBM", "MKV"].map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
                <select
                  aria-label="Media type"
                  value={kind}
                  onChange={(e) => H(e.target.value)}
                >
                  {["Any media", "Video", "Audio", "Video Only"].map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
                <select
                  aria-label="Resolution"
                  value={res}
                  onChange={(e) => L(e.target.value)}
                >
                  <option>Any resolution</option>
                  {[
                    ...new Set(rows.map((x) => x.resolution).filter(Boolean)),
                  ].map((x) => (
                    <option key={x} value={x}>
                      {x}p
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Sort"
                  value={sort}
                  onChange={(e) => A(e.target.value)}
                >
                  {["Newest", "Oldest", "Largest", "Title"].map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
                <button onClick={() => remove()}>Clear history</button>
              </div>
              {!filtered.length && <article>No matching downloads.</article>}
              {filtered.map((r) => (
                <article
                  key={r.id}
                  className="flex gap-3 items-center flex-wrap"
                >
                  <img src={r.thumbnail} alt="" />
                  <div className="flex-1 min-w-32">
                    <h3>{r.title}</h3>
                    {r.mode} · {r.resolution && r.resolution + "p · "}
                    {r.format} · {size(r.size)} ·{" "}
                    {new Date(r.date).toLocaleString()}
                  </div>
                  <a aria-label="Download again" download href={file(r.id)}>
                    <Download />
                  </a>
                  <button
                    aria-label="Delete record"
                    onClick={() => remove(r.id)}
                  >
                    <Trash2 />
                  </button>
                </article>
              ))}
            </>
          ) : page === 3 ? (
            <>
              <h2>About AudioExtract</h2>
              <article className="grid gap-4">
                <h3>
                  <AudioLines />
                  AudioExtract 2.1.0
                </h3>
                <strong>Created by @shubhh</strong>
                <p>
                  Save authorized video, silent footage or audio for offline
                  use. Choose original streams, MP4, WebM, MKV, MP3, WAV, M4A,
                  AAC, FLAC or Opus.
                </p>
                <p>
                  Built with React, TypeScript, FastAPI, SQLite, yt-dlp and
                  FFmpeg.
                </p>
                <p>
                  {s.managed
                    ? "Files are processed on the host. History belongs to this browser session."
                    : "Files and history stay on this computer."}{" "}
                  Fetching media contacts YouTube. No advertising or analytics.
                </p>
                <p>
                  Use only content you own or have permission to save. Respect
                  platform rules and copyright.
                </p>
              </article>
            </>
          ) : (
            <>
              <h2>Settings</h2>
              <article className="grid gap-5">
                {!s.managed && (
                  <>
                    <h3>
                      <Gauge />
                      Download speed
                    </h3>
                    <div className="filters">
                      {[
                        ["Stable", 1, 1],
                        ["Balanced", 4, 2],
                        ["Turbo", 16, 1],
                      ].map(([name, fragments, limit]) => (
                        <button
                          key={name}
                          aria-pressed={
                            s.fragments === fragments && s.limit === limit
                          }
                          onClick={() => S({ ...s, fragments, limit })}
                        >
                          {name}
                        </button>
                      ))}
                    </div>
                    <p>
                      Applies to new transfers. More fragments can help on
                      supported streams. Actual speed depends on the source.
                    </p>
                    {select(
                      "Fragments per download",
                      "fragments",
                      [1, 4, 8, 16],
                      "",
                      true,
                    )}
                    <label>
                      Speed per transfer
                      <select
                        value={s.bandwidth ? "custom" : "unlimited"}
                        onChange={(e) =>
                          S({
                            ...s,
                            bandwidth: e.target.value === "custom" ? 1024 : 0,
                          })
                        }
                      >
                        <option value="unlimited">Unlimited</option>
                        <option value="custom">Custom limit</option>
                      </select>
                    </label>
                    {!!s.bandwidth && (
                      <label>
                        Limit in KiB/s (uses one connection)
                        <input
                          className="field"
                          type="number"
                          min="1"
                          max="1000000"
                          value={s.bandwidth}
                          onChange={(e) =>
                            S({
                              ...s,
                              bandwidth: Math.max(1, Number(e.target.value)),
                            })
                          }
                        />
                      </label>
                    )}
                    {select(
                      "Automatic retries (0 = off)",
                      "retries",
                      [0, 1, 2, 3, 4, 5, 6, 7, 8],
                      "",
                      true,
                    )}
                    {select(
                      "Priority for new jobs",
                      "priority",
                      ["Low", "Normal", "High"],
                      "",
                      true,
                    )}
                    <label>
                      <input
                        type="checkbox"
                        checked={s.resume}
                        onChange={(e) => S({ ...s, resume: e.target.checked })}
                      />{" "}
                      Resume interrupted transfers on startup
                    </label>
                  </>
                )}
                {select("Default format", "format", formats, "", true)}
                {quality(true)}
                {!s.managed && (
                  <label>
                    Download directory
                    <input
                      className="field w-full"
                      value={s.directory}
                      onChange={(e) => S({ ...s, directory: e.target.value })}
                    />
                  </label>
                )}
                {select(
                  "Filename",
                  "naming",
                  ["Title", "Title + ID", "Channel + Title"],
                  "",
                  true,
                )}
                {!s.managed &&
                  select(
                    "Simultaneous downloads",
                    "limit",
                    [1, 2, 3, 4, 5],
                    "",
                    true,
                  )}
                {select("Theme", "theme", ["dark", "light"], "", true)}
                {(s.managed ? ["auto"] : ["auto", "cleanup"]).map((k, i) => (
                  <label key={k}>
                    <input
                      type="checkbox"
                      checked={s[k]}
                      onChange={(e) => S({ ...s, [k]: e.target.checked })}
                    />{" "}
                    {i
                      ? "Clean abandoned temporary files on startup"
                      : "Automatically save a browser copy"}
                  </label>
                ))}
                <button className="primary" onClick={() => save(s)}>
                  Save settings
                </button>
              </article>
            </>
          )}
        </motion.div>
      </main>
      <footer>
        <h3>
          <ShieldCheck />
          AudioExtract — No ads. No distractions. Just media.
        </h3>
        <p>Made with ❤️ by @shubhh</p>Only download content you own or have
        permission to download.
      </footer>
      {msg && <aside role="status">{msg}</aside>}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
