"use client";
import {
  useEffect,
  useRef,
  useState,
  type ReactNode,
  type CSSProperties,
} from "react";
import {
  PanelLeft,
  PanelRight,
  Sun,
  Moon,
  ChevronDown,
  ChevronUp,
  ChevronRight,
  Plus,
  Folder,
  FolderOpen,
  Box,
  Atom,
  Hexagon,
  Layers,
  Download,
  Upload,
  ArrowUp,
  ArrowUpRight,
  BookOpen,
  FlaskConical,
  Activity,
  SquareTerminal,
  CircleUserRound,
  X,
  Check,
  Play,
  Focus,
  Search,
  SlidersHorizontal,
  LoaderCircle,
  FileText,
  StopCircle,
  Orbit,
  CheckCircle2,
} from "lucide-react";
import Viewer from "../components/Viewer";
import Results from "../components/Results";
import { Button } from "../components/ui/button";
import {
  api,
  active,
  toggle,
  type Project,
  type Region,
  type Asset,
  type Account,
  type Summary,
  type Plan,
  type Job,
  type Tools,
} from "../components/types";

function Mark() {
  return (
    <svg
      width="27"
      height="27"
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
    >
      <g stroke="currentColor" strokeWidth="2.35">
        <ellipse cx="15" cy="15" rx="13" ry="8" transform="rotate(-45 15 15)" />
        <ellipse cx="15" cy="15" rx="13" ry="8" transform="rotate(45 15 15)" />
        <path d="m18 18 11 11" strokeLinecap="round" />
      </g>
      <circle cx="15" cy="15" r="2.3" fill="currentColor" />
    </svg>
  );
}
function Group({
  name,
  children,
  count,
  open = true,
}: {
  name: string;
  children: ReactNode;
  count: number;
  open?: boolean;
}) {
  const [expanded, set] = useState(open);
  return (
    <section>
      <button
        className="groupHead"
        onClick={() => set(!expanded)}
        aria-expanded={expanded}
      >
        {expanded ? <ChevronDown /> : <ChevronRight />}
        {name}
        <span className="spacer" />
        <em>{count}</em>
      </button>
      {expanded && <div className="items">{children}</div>}
    </section>
  );
}
function Resize({ side, on }: { side: string; on: (n: number) => void }) {
  return (
    <div
      className={"resize " + side}
      role="separator"
      aria-label={"Resize " + side}
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key.startsWith("Arrow"))
          on((["ArrowLeft", "ArrowUp"].includes(e.key) ? -1 : 1) * 16);
      }}
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => {
        if (e.currentTarget.hasPointerCapture(e.pointerId))
          on(side === "bottom" ? e.movementY : e.movementX);
      }}
    />
  );
}
const dbs: Record<string, string> = {
  rcsb: "RCSB PDB",
  uniprot: "UniProt",
  pubchem: "PubChem",
  chembl: "ChEMBL",
};
const initial = { size: 12, seed: 41, modes: 4, effort: 2, prep: "meeko" };
const sampleCenter = [26.911, 6.126, 4.179];

export default function Workspace() {
  const [p, setP] = useState<Project>(),
    [projects, setProjects] = useState<Summary[]>([]),
    [account, setAccount] = useState<Account>(),
    [tools, setTools] = useState<Tools>({});
  const [dark, setDark] = useState(false),
    [left, L] = useState(true),
    [right, R] = useState(true),
    [width, W] = useState(236),
    [side, S] = useState(336),
    [height, H] = useState(152);
  const [consoleOpen, C] = useState(true),
    [tab, Tab] = useState("Console"),
    [dialog, D] = useState(""),
    [error, E] = useState(""),
    [busy, B] = useState(false);
  const [protein, P] = useState(""),
    [ligands, M] = useState<string[]>([]),
    [solo, Only] = useState<Asset>(),
    [poses, Show] = useState<string[]>([]),
    [marks, MarkAtoms] = useState<string[]>([]),
    [residues, Select] = useState<string[]>([]);
  const [region, Center] = useState<number[]>(),
    [hits, Hits] = useState<Region[]>([]),
    [engines, Engines] = useState(["afvs", "rigid"]),
    [options, Options] = useState(initial),
    [library, Library] = useState(""),
    [screen, Screen] = useState({
      mode: "tranche_min_score",
      budget: 6,
      pilot: 3,
      compare: 1,
      maxMW: 500,
      maxLogP: 5,
    });
  const screening = dialog === "Screening campaign";
  const [results, ResultsOpen] = useState(false),
    [jid, J] = useState(""),
    [message, Text] = useState(""),
    [qwen, AI] = useState(false),
    [pending, Pending] = useState(""),
    [detail, Detail] = useState<Asset>();
  const [db, Db] = useState("rcsb"),
    [query, Q] = useState(""),
    [found, Found] = useState<Summary[]>(),
    [login, Login] = useState(""),
    [pass, Pass] = useState(""),
    [title, Title] = useState("");
  const scroll = useRef<HTMLDivElement>(null),
    modal = useRef<HTMLDialogElement>(null),
    upload = useRef<HTMLInputElement>(null),
    boot = useRef(false);
  const base = "projects/" + p?.id;
  const assets = p?.assets || [],
    proteins = assets.filter((a) => a.kind === "protein"),
    libraries = assets.filter((a) => a.kind === "library"),
    libraryAsset = libraries.find((a) => a.id === library) || libraries[0],
    molecules = assets.filter((a) => a.kind === "ligand"),
    target = proteins.find((a) => a.id === protein);
  const reference = target?.ref
    ? assets.find((a) => a.kind === "reference")
    : undefined;
  const job = p?.jobs.find((j) => j.id === jid) || p?.jobs[0],
    running = active(p?.state);
  const label =
    solo?.name || [target?.name, target?.code].filter(Boolean).join("  ·  ");
  const [clock, tick] = useState(Date.now());
  function notify(e: unknown) {
    E(e instanceof Error ? e.message : String(e));
  }
  async function act(fn: () => Promise<void>) {
    if (busy) return;
    B(true);
    E("");
    try {
      await fn();
    } catch (e) {
      notify(e);
    } finally {
      B(false);
    }
  }
  function open(name: string) {
    E("");
    D(name);
  }
  function choose(a?: Asset, project = p) {
    P(a?.id || "");
    Only(undefined);
    Select([]);
    MarkAtoms([]);
    Hits([]);
    ResultsOpen(false);
    Center(a?.ref ? sampleCenter : undefined);
    Show(
      a?.ref
        ? project?.assets
            .filter((b) => b.kind === "reference")
            .map((b) => b.sha) || []
        : [],
    );
  }
  function load(project: Project) {
    setP(project);
    choose(
      project.assets.find((a) => a.kind === "protein"),
      project,
    );
    J("");
    Text("");
    M(
      project.assets
        .filter((a) => a.kind === "ligand" && a.ready)
        .slice(0, 8)
        .map((a) => a.id),
    );
    Tab("Console");
    open("");
  }
  function init(mode = "start") {
    return act(async () => {
      const a = await api<{
        user: Account;
        project: Project;
        projects: Summary[];
      }>("session", { mode, username: login, password: pass });
      Pass("");
      setAccount(a.user);
      if (!a.user) {
        setP(undefined);
        setProjects([]);
        open("Account");
        return;
      }
      setProjects(a.projects);
      load(a.project);
      setTools(await api<Tools>("tools"));
    });
  }
  useEffect(() => {
    if (boot.current) return;
    boot.current = true;
    setDark(localStorage.getItem("scheme") === "dark");
    if (innerWidth < 1050) L(false);
    if (innerWidth < 760) {
      R(false);
      C(false);
    }
    void init();
  }, []);
  useEffect(() => {
    if (dialog) modal.current?.showModal();
    else modal.current?.close();
  }, [dialog]);
  useEffect(() => {
    const box = scroll.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, [pending, p?.history.length, p?.id]);
  useEffect(() => {
    if (!running || !p) return;
    let gone = false;
    const timer = setInterval(async () => {
      try {
        tick(Date.now());
        const updated = await api<Project>(base);
        if (gone) return;
        setP((prev) => (prev && prev.rev > updated.rev ? prev : updated));
        if (
          !active(updated.state) &&
          updated.jobs[0]?.results.some((r) => r.poses.length)
        ) {
          viewJob(updated.jobs[0]);
          Tab("Results");
        }
      } catch (e) {
        notify(e);
      }
    }, 650);
    return () => {
      gone = true;
      clearInterval(timer);
    };
  }, [running, base]);
  function show(poses: string[], marks: string[]) {
    Only(undefined);
    Show(poses);
    MarkAtoms(marks);
  }
  function viewJob(j: Job) {
    const best = j.campaign?.rankings[0]?.sha;
    const r = j.results.find((r) =>
      best ? r.poses[0]?.sha === best : r.poses.length,
    );
    choose(proteins.find((a) => a.id === j.params.protein));
    Center(j.params.center);
    J(j.id);
    C(true);
    if (r) {
      show(
        j.results
          .filter((x) => x.ligand === r.ligand && x.poses.length)
          .map((x) => x.poses[0].sha),
        [],
      );
      ResultsOpen(true);
    }
    if (innerWidth < 760) {
      L(false);
      R(false);
    }
  }
  function regionSelect(h: Region) {
    Center(h.center);
    MarkAtoms(Object.keys(h.contacts));
    Only(undefined);
  }
  function plan() {
    Only(undefined);
    open("Docking setup");
  }
  function search(db = "rcsb", q = "") {
    Db(db);
    Q(q);
    Found(undefined);
    open("Import structures");
  }
  function ask(text: string) {
    if (!text.trim() || busy) return;
    Text("");
    Pending(text);
    void act(async () => {
      const updated = await api<Project>(base + "/agent", {
        text,
        protein,
        ligands,
        residues,
        center: region,
        pose: poses[0] || "",
        job: job?.id || "",
        qwen,
      });
      setP(updated);
      const m = updated.history.at(-1)!;
      if (m.action === "screen") open("Screening campaign");
      if (m.action === "dock") {
        Engines(m.engines!);
        plan();
      }
      if (m.hits) {
        Hits(m.hits);
        if (m.hits[0]) regionSelect(m.hits[0]);
      }
      if (m.contacts) {
        MarkAtoms(Object.keys(m.contacts));
        Only(undefined);
      }
      if (
        ["compare", "rank"].includes(m.action) &&
        job?.results.some((r) => r.poses.length)
      )
        viewJob(job);
      if (m.action === "export") location.href = "/api/" + base + "/export";
      if (m.action === "search") search(m.db, m.query);
    }).finally(() => Pending(""));
  }
  function submit() {
    void act(async () => {
      const plan: Plan = {
        ...options,
        protein,
        ligands: screening ? [libraryAsset!.id] : ligands,
        engines: screening
          ? screen.compare
            ? ["afvs", "rigid"]
            : ["afvs"]
          : engines,
        center: region!,
      };
      const updated = await api<Project>(base + "/jobs", {
        plan,
        screen: screening ? screen : undefined,
        approved: true,
      });
      setP(updated);
      J("");
      ResultsOpen(false);
      C(true);
      Tab("Console");
      open("");
      tick(Date.now());
      if (innerWidth < 760) {
        L(false);
        R(false);
      }
    });
  }
  function imported(updated: Project) {
    const a = updated.assets.at(-1)!;
    setP(updated);
    open("");
    if (a.kind === "protein") choose(a, updated);
    else if (a.kind === "ligand") {
      if (a.ready) M([...ligands, a.id]);
      Only(a);
    } else {
      Detail(a);
      open("Structure details");
    }
  }
  function inspect(a: Asset) {
    Detail(a);
    open("Structure details");
  }
  const total = screening
    ? screen.budget + screen.compare
    : engines.length * ligands.length;
  const invalidCampaign =
    screening &&
    (!libraryAsset ||
      !tools.afvs?.available ||
      screen.budget > (libraryAsset.count || 0) ||
      screen.pilot >= screen.budget ||
      screen.compare > screen.budget ||
      options.modes > 4 ||
      total * options.effort > 96 ||
      screen.budget < 2 ||
      screen.budget > 24 ||
      screen.pilot < 1 ||
      screen.pilot > 12 ||
      screen.compare < 0 ||
      screen.compare > 4);
  function uploadLibrary(file: File) {
    void act(async () => {
      if (file.size > 1000000) throw Error("Use a SMILES library under 1 MB.");
      const updated = await api<Project>(base + "/upload", {
        name: file.name,
        text: await file.text(),
        kind: "library",
      });
      const asset = updated.assets.at(-1)!;
      setP(updated);
      Library(asset.id);
      const budget = Math.min(6, asset.count!);
      Screen({ ...screen, budget, pilot: Math.min(3, budget - 1), compare: 1 });
    });
  }
  const promptTexts = [
    "Identify binding pockets",
    "Dock selected molecules",
    "Highlight interacting residues",
  ];
  const workspaceStyle = {
    "--left": width + "px",
    "--right": side + "px",
    "--bottom": height + "px",
  } as CSSProperties;
  const regionText = region
    ? region.map((n) => n.toFixed(2)).join(", ") + " Å"
    : "No region selected";
  const closeDrawer = () => {
    if (innerWidth < 1050) L(false);
  };
  return (
    <main style={workspaceStyle} className={dark ? "dark" : ""}>
      <header>
        <div className="brand">
          <Mark />
          quantein
        </div>
        <span className="divider" />
        <button
          title="Toggle explorer"
          onClick={() => {
            L(!left);
            if (innerWidth < 760) R(false);
          }}
        >
          <PanelLeft />
        </button>
        <button className="project" onClick={() => open("Projects")}>
          <Folder />
          {p?.name || "Workspace"}
          <ChevronDown />
        </button>
        <div className="spacer" />
        {p && (
          <a className="export" href={"/api/" + base + "/export"}>
            <Download />
            <span>Export</span>
          </a>
        )}
        <button
          title="Toggle theme"
          onClick={() => {
            localStorage.setItem("scheme", dark ? "light" : "dark");
            setDark(!dark);
          }}
        >
          {dark ? <Sun /> : <Moon />}
        </button>
        <button
          title="Toggle agent"
          onClick={() => {
            R(!right);
            if (innerWidth < 760) L(false);
          }}
        >
          <PanelRight />
        </button>
        <button title="Account" onClick={() => open("Account")}>
          <CircleUserRound />
        </button>
      </header>
      {p ? (
        <div className="workspace">
          {left && (
            <aside className="explorer">
              <Resize
                side="left"
                on={(dx) => W((w) => Math.min(400, Math.max(200, w + dx)))}
              />
              <div className="panelTitle">
                Explorer
                <span className="spacer" />
                <button title="New project" onClick={() => open("Projects")}>
                  <Plus />
                </button>
              </div>
              <div className="tree">
                <Group name="Proteins" count={proteins.length}>
                  {proteins.map((a) => (
                    <div
                      key={a.id}
                      className={
                        "file " + (protein === a.id && !solo ? "active" : "")
                      }
                    >
                      <button
                        className="fileName"
                        onClick={() => {
                          choose(a);
                          closeDrawer();
                        }}
                      >
                        <Atom />
                        <span>{a.name}</span>
                      </button>
                      <button
                        title="Protein details"
                        onClick={() => inspect(a)}
                      >
                        {a.code || <FileText />}
                      </button>
                    </div>
                  ))}
                  {!proteins.length && (
                    <button onClick={() => search()}>+ Add protein</button>
                  )}
                </Group>
                <Group name="Molecules" count={molecules.length}>
                  {molecules.map((a) => (
                    <div
                      key={a.id}
                      className={"file " + (solo?.id === a.id ? "active" : "")}
                    >
                      <button
                        className="fileName"
                        title={a.smiles}
                        onClick={() => {
                          Only(a);
                          ResultsOpen(false);
                          closeDrawer();
                        }}
                      >
                        <Hexagon />
                        <span>{a.name}</span>
                      </button>
                      <input
                        type="checkbox"
                        aria-label={"Include " + a.name}
                        disabled={!a.ready}
                        checked={ligands.includes(a.id)}
                        onChange={() => M(toggle(ligands, a.id))}
                      />
                    </div>
                  ))}
                  {!molecules.length && (
                    <button onClick={() => search("pubchem")}>
                      + Add molecule
                    </button>
                  )}
                </Group>
                <Group name="Docking jobs" count={p.jobs.length}>
                  <button
                    disabled={running}
                    onClick={() => open("Screening campaign")}
                  >
                    <Layers />
                    Screen library
                  </button>
                  {p.jobs.slice(0, 8).map((j, i) => (
                    <button
                      key={j.id}
                      onClick={() => {
                        viewJob(j);
                        Tab("Console");
                        closeDrawer();
                      }}
                    >
                      <Activity />
                      {j.campaign ? "Screen" : "Run"} {p.jobs.length - i} ·{" "}
                      {j.state}
                    </button>
                  ))}
                  {!p.jobs.length && <small>No jobs yet</small>}
                </Group>
                <Group
                  name="Results"
                  count={p.jobs.filter((j) => j.results.length).length}
                >
                  {p.jobs.map(
                    (j, i) =>
                      j.results.length > 0 && (
                        <button
                          key={j.id}
                          onClick={() => {
                            viewJob(j);
                            closeDrawer();
                          }}
                        >
                          <Layers />
                          Run {p.jobs.length - i} ·{" "}
                          {j.results.flatMap((r) => r.poses).length} poses
                        </button>
                      ),
                  )}
                  {!p.jobs.length && <small>No predictions yet</small>}
                </Group>
                <Group name="Research files" count={assets.length} open={false}>
                  {assets.map((a) => (
                    <button key={a.id} onClick={() => inspect(a)}>
                      <FileText />
                      {a.name}
                    </button>
                  ))}
                </Group>
                <Button
                  variant="outline"
                  className="import"
                  onClick={() => search()}
                >
                  <Plus />
                  Import structures
                </Button>
              </div>
              <div className="bottomNav">
                <button onClick={() => open("Model library")}>
                  <BookOpen />
                  Model library
                </button>
                <button onClick={() => open("Benchmarks")}>
                  <FlaskConical />
                  Benchmarks
                </button>
              </div>
            </aside>
          )}
          <div className="middle">
            <div className="bar">
              <Box />
              Molecular workspace
              <div className="spacer" />
              {solo && (
                <button onClick={() => Only(undefined)}>Show complex</button>
              )}
              <Button disabled={running} onClick={plan}>
                <Play />
                Dock<span className="long"> molecules</span>
              </Button>
            </div>
            {target || solo ? (
              <Viewer
                base={"/api/" + base}
                protein={solo ? undefined : target?.sha}
                poses={solo ? [solo.sha] : poses}
                dark={dark}
                region={region}
                marks={[...marks, ...residues]}
                focus={results || marks.length > 0}
                label={
                  label.slice(0, 48) +
                  (solo
                    ? ""
                    : poses[0] === reference?.sha && reference
                      ? " · BNZ crystal"
                      : poses.length
                        ? " · " +
                          poses
                            .map(
                              (sha) =>
                                job?.results.find((r) =>
                                  r.poses.some((p) => p.sha === sha),
                                )?.engine || "crystal",
                            )
                            .join(" + ")
                        : "")
                }
                select={(id) => Select((xs) => toggle(xs, id))}
              />
            ) : (
              <div className="blank">
                <Atom />
                Add a protein or a molecule to begin.
                <Button onClick={() => search()}>Import structures</Button>
              </div>
            )}
            {(residues.length > 0 || marks.length > 0 || solo || results) && (
              <div className="selection">
                {solo ? (
                  <button onClick={() => inspect(solo)}>
                    {solo.smiles} · {solo.mw?.toFixed(2)} Da <ArrowUpRight />
                  </button>
                ) : (
                  <>
                    {results && job && (
                      <button onClick={() => viewJob(job)}>
                        <Layers />
                        Overlay
                      </button>
                    )}
                    {reference && results && (
                      <button
                        onClick={() =>
                          show(toggle(poses, reference.sha), marks)
                        }
                      >
                        Crystal {poses.includes(reference.sha) && <Check />}
                      </button>
                    )}
                    {residues.length > 0 && (
                      <button
                        onClick={() =>
                          ask("Define a binding region from selected residues")
                        }
                      >
                        <Focus />
                        Use {residues.length} residues
                      </button>
                    )}
                    <span>{[...residues, ...marks].join(" · ")}</span>
                    <button
                      title="Clear selections"
                      onClick={() => {
                        Select([]);
                        MarkAtoms([]);
                        ResultsOpen(false);
                      }}
                    >
                      <X />
                    </button>
                  </>
                )}
              </div>
            )}
            <div className={"console " + (consoleOpen ? "expanded" : "")}>
              {consoleOpen && (
                <Resize
                  side="bottom"
                  on={(dy) =>
                    H((h) => Math.min(innerHeight * 0.6, Math.max(132, h - dy)))
                  }
                />
              )}
              <div className="tabs">
                {["Console", "Results", "Parameters"].map((t, i) => (
                  <button
                    className={t === tab ? "chosen" : ""}
                    key={t}
                    onClick={() => {
                      Tab(t);
                      C(true);
                    }}
                  >
                    {!i && <SquareTerminal />}
                    {t}
                  </button>
                ))}
                <div className="spacer" />
                {active(job?.state) && (
                  <button
                    onClick={() =>
                      act(async () =>
                        setP(
                          await api<Project>(base + "/cancel/" + job?.id, {}),
                        ),
                      )
                    }
                  >
                    <StopCircle />
                    Cancel
                  </button>
                )}
                <button title="Toggle console" onClick={() => C(!consoleOpen)}>
                  {consoleOpen ? <ChevronDown /> : <ChevronUp />}
                </button>
              </div>
              {consoleOpen && (
                <div className="consoleBody">
                  {tab === "Console" && (
                    <>
                      {job ? (
                        <>
                          <div className="row">
                            {job.state} · {job.progress}% ·{" "}
                            {Math.max(
                              0,
                              ((job.finish || clock) - job.start) / 1000,
                            ).toFixed(1)}{" "}
                            s · 1 CPU / run
                            <progress max={100} value={job.progress} />
                          </div>
                          {job.campaign && (
                            <div>
                              {job.campaign.stage} ·{" "}
                              {job.campaign.rankings.length} scored of{" "}
                              {job.campaign.size} rows ·{" "}
                              {job.campaign.settings.budget} docking budget
                            </div>
                          )}
                          {job.logs.map((l, i) => (
                            <div key={i}>› {l}</div>
                          ))}
                        </>
                      ) : (
                        <>
                          <div>
                            <CheckCircle2 /> Workspace ready · local session
                          </div>
                          {target && (
                            <div>
                              <CheckCircle2 /> {target.code || "PDB"} ·{" "}
                              {target.residues} residues · {target.atoms} atoms
                            </div>
                          )}
                          <div>
                            <CheckCircle2 /> {ligands.length} molecules selected
                            · {running ? "Running" : "Idle"}
                          </div>
                        </>
                      )}
                    </>
                  )}
                  {tab === "Results" &&
                    (job?.results.length ? (
                      <>
                        <button onClick={() => viewJob(job)}>
                          Compare poses <ArrowUpRight />
                        </button>
                        {job.results.map((r) => (
                          <div key={r.engine + r.ligand}>
                            {r.name} · {r.engine} ·{" "}
                            {r.error ||
                              r.poses[0].score +
                                " " +
                                r.unit +
                                " · " +
                                r.cpuSeconds +
                                " CPU s · " +
                                r.peakMiB +
                                " MiB"}
                          </div>
                        ))}
                      </>
                    ) : (
                      "No results for this run."
                    ))}
                  {tab === "Parameters" && (
                    <pre>
                      {JSON.stringify(
                        (job && {
                          ...job.params,
                          screen: job.campaign?.settings,
                        }) || {
                          ...options,
                          engines,
                          region: regionText,
                        },
                        null,
                        2,
                      )}
                    </pre>
                  )}
                </div>
              )}
            </div>
            {results && job && (
              <Results
                job={job}
                tools={tools}
                poses={poses}
                show={show}
                close={() => ResultsOpen(false)}
              />
            )}
          </div>
          {right && (
            <aside className="agent">
              <Resize
                side="right"
                on={(dx) => S((s) => Math.min(550, Math.max(290, s - dx)))}
              />
              <div className="panelTitle">
                <Orbit />
                Quantein Agent
                <div className="spacer" />
                <button
                  title="Agent settings"
                  onClick={() => open("Agent settings")}
                >
                  <SlidersHorizontal />
                </button>
              </div>
              <div className="thread" ref={scroll} aria-live="polite">
                {!p.history.length && (
                  <div className="intro">
                    <div className="agentMark">
                      <Mark />
                    </div>
                    <h2>How can I help?</h2>
                    <p>
                      {target
                        ? "I can explore binding sites, run docking jobs and compare poses in this project."
                        : "Import an experimental structure or search a public database to begin."}
                    </p>
                    {(target
                      ? promptTexts
                      : [
                          "Find an experimental structure",
                          "Import candidate molecules",
                        ]
                    ).map((t) => (
                      <button key={t} disabled={busy} onClick={() => ask(t)}>
                        {t}
                        <ArrowUpRight />
                      </button>
                    ))}
                  </div>
                )}
                {p.history.map((m, i) => (
                  <div key={i}>
                    <div className="question">{m.text}</div>
                    <div className="answer">
                      <div className="row">
                        <Mark />
                        {m.model}
                      </div>
                      {m.answer}
                    </div>
                  </div>
                ))}
                {pending && (
                  <>
                    <div className="question">{pending}</div>
                    <LoaderCircle className="animate-spin" />
                  </>
                )}
                {hits.map((h, i) => (
                  <button
                    className="hit"
                    key={i}
                    onClick={() => regionSelect(h)}
                  >
                    <Focus />
                    Site {i + 1} · {Object.keys(h.contacts).length} residues{" "}
                    {region === h.center && <Check />}
                  </button>
                ))}
              </div>
              <div className="composer">
                <div className="context">
                  {target && (
                    <span>
                      <Atom />
                      {target.code || target.name.slice(0, 12)}
                    </span>
                  )}
                  <span>
                    <Hexagon />
                    {ligands.length} selected
                  </span>
                  {residues.length > 0 && (
                    <span>{residues.length} residues</span>
                  )}
                </div>
                <textarea
                  aria-label="Ask Quantein"
                  placeholder="Ask Quantein…"
                  rows={3}
                  value={message}
                  onChange={(e) => Text(e.target.value)}
                  onKeyDown={(e) => {
                    if (
                      e.key === "Enter" &&
                      !e.shiftKey &&
                      !e.nativeEvent.isComposing
                    ) {
                      e.preventDefault();
                      ask(message);
                    }
                  }}
                />
                <div className="row">
                  <button title="Import" onClick={() => search()}>
                    <Plus />
                  </button>
                  <button onClick={() => open("Agent settings")}>
                    {qwen ? "Qwen · Ollama" : "Local commands"}
                    <ChevronDown />
                  </button>
                  <div className="spacer" />
                  <Button
                    title="Send"
                    size="icon"
                    onClick={() => ask(message)}
                    disabled={busy || !message.trim()}
                  >
                    <ArrowUp />
                  </Button>
                </div>
              </div>
            </aside>
          )}
        </div>
      ) : (
        <div className="blank">
          {busy ? (
            "Opening workspace…"
          ) : (
            <Button onClick={() => init()}>Open workspace</Button>
          )}
        </div>
      )}
      {error && !dialog && (
        <div role="alert" className="toast">
          {error}
          <button onClick={() => E("")}>
            <X />
          </button>
        </div>
      )}
      <dialog
        ref={modal}
        onCancel={() => open("")}
        onClick={(e) => {
          if (e.target === modal.current) open("");
        }}
      >
        <div className="sheet">
          <div className="row">
            <h2>{dialog}</h2>
            <div className="spacer" />
            <button aria-label="Close" onClick={() => open("")}>
              <X />
            </button>
          </div>
          {dialog === "Projects" && (
            <>
              {projects.map((a) => (
                <button
                  key={a.id}
                  onClick={() =>
                    act(async () =>
                      load(await api<Project>("projects/" + a.id)),
                    )
                  }
                >
                  <FolderOpen />
                  {a.name}
                  {a.id === p?.id && <Check />}
                </button>
              ))}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  act(async () => {
                    const a = await api<Project>("projects", { name: title });
                    setProjects([a, ...projects]);
                    load(a);
                    Title("");
                  });
                }}
              >
                <input
                  placeholder="New project name"
                  required
                  value={title}
                  onChange={(e) => Title(e.target.value)}
                />
                <Button disabled={busy}>Create</Button>
              </form>
            </>
          )}
          {dialog === "Import structures" && (
            <>
              <p>
                Search a public database or import a private PDB or V2000 SDF
                file. Only the search term and chosen public accession leave
                this workspace.
              </p>
              <select
                aria-label="Database"
                value={db}
                onChange={(e) => {
                  Db(e.target.value);
                  Found(undefined);
                }}
              >
                {Object.entries(dbs).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  act(async () =>
                    Found(
                      await api<Summary[]>("search", {
                        db,
                        query,
                        authorized: true,
                      }),
                    ),
                  );
                }}
              >
                <input
                  aria-label="Search term"
                  required
                  placeholder={
                    db === "rcsb"
                      ? "Protein name or PDB ID"
                      : "Name or accession"
                  }
                  value={query}
                  onChange={(e) => Q(e.target.value)}
                />
                <Button disabled={busy}>
                  <Search />
                  Search
                </Button>
              </form>
              {found?.map((a) => (
                <button
                  key={a.id}
                  className="record"
                  disabled={busy}
                  onClick={() =>
                    act(async () =>
                      imported(
                        await api<Project>(base + "/retrieve", {
                          db,
                          query: a.id,
                          authorized: true,
                        }),
                      ),
                    )
                  }
                >
                  <Plus />
                  {a.id} · {a.name}
                </button>
              ))}
              {found && !found.length && <p>No matches.</p>}
              <input
                hidden
                type="file"
                ref={upload}
                accept=".pdb,.sdf,.mol"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  e.target.value = "";
                  if (f)
                    act(async () => {
                      if (f.size > 5000000)
                        throw Error("Upload a file under 5 MB.");
                      imported(
                        await api<Project>(base + "/upload", {
                          name: f.name,
                          text: await f.text(),
                          kind: f.name.toLowerCase().endsWith(".pdb")
                            ? "protein"
                            : "ligand",
                        }),
                      );
                    });
                }}
              />
              <Button
                variant="outline"
                disabled={busy}
                onClick={() => upload.current?.click()}
              >
                <Upload />
                Upload local file
              </Button>
            </>
          )}
          {dialog === "Structure details" && detail && (
            <>
              <b>{detail.name}</b>
              <p>{detail.source}</p>
              <pre>{JSON.stringify(detail, null, 2)}</pre>
              {detail.pdb?.slice(0, 6).map((k) => (
                <button key={k} onClick={() => search("rcsb", k)}>
                  Search PDB {k}
                </button>
              ))}
              <a href={"/api/" + base + "/files/" + detail.sha}>
                Download structure or sequence
              </a>
            </>
          )}
          {dialog === "Agent settings" && (
            <>
              <p>
                Local commands use a fixed set of supported intents. Qwen uses
                the configured Ollama host to select a tool from the same list.
                It receives your prompt, public accessions, selected residues,
                center, recent actions, job status and top scores.
              </p>
              <Button
                variant={qwen ? "outline" : "default"}
                onClick={() => {
                  AI(false);
                  open("");
                }}
              >
                Local commands
              </Button>
              <Button
                variant={qwen ? "default" : "outline"}
                onClick={() => {
                  AI(true);
                  open("");
                }}
              >
                Qwen 3 · local Ollama
              </Button>
            </>
          )}
          {(dialog === "Docking setup" || screening) && (
            <>
              <div className="row">
                <Button
                  variant={screening ? "outline" : "default"}
                  onClick={plan}
                >
                  Selected molecules
                </Button>
                <Button
                  variant={screening ? "default" : "outline"}
                  onClick={() => open("Screening campaign")}
                >
                  Screen library
                </Button>
              </div>
              <p>
                {screening
                  ? "AdaptiveFlow groups compounds by mass and logP. Vina pilot scores guide which groups to sample next."
                  : "Review the receptor, ligands and binding region before starting."}{" "}
                Each run uses one CPU with a five-minute time limit.
              </p>
              <label>
                Receptor
                <select
                  value={protein}
                  onChange={(e) =>
                    choose(proteins.find((a) => a.id === e.target.value))
                  }
                >
                  <option value="">Choose a protein</option>
                  {proteins.map((a) => (
                    <option value={a.id} key={a.id}>
                      {a.name}
                    </option>
                  ))}
                </select>
              </label>
              {screening ? (
                <>
                  <label>
                    Upload SMILES library
                    <input
                      aria-label="Upload SMILES library"
                      type="file"
                      accept=".smi,.txt"
                      disabled={busy}
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        e.target.value = "";
                        if (f) uploadLibrary(f);
                      }}
                    />
                  </label>
                  <small>
                    One SMILES and optional unique ID per line, separated by a
                    space. Up to 10,000 rows or 1 MB. No header.
                  </small>
                  {libraryAsset && (
                    <label>
                      Project library
                      <select
                        value={libraryAsset.id}
                        onChange={(e) => Library(e.target.value)}
                      >
                        {libraries.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.name} · {a.count} rows
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  <label>
                    Tranche selection
                    <select
                      value={screen.mode}
                      onChange={(e) =>
                        Screen({ ...screen, mode: e.target.value })
                      }
                    >
                      <option value="tranche_min_score">
                        ATG · lowest pilot score
                      </option>
                      <option value="tranche_ave_score">
                        ATG · mean pilot score
                      </option>
                    </select>
                  </label>
                  <div className="fields">
                    {(
                      [
                        ["pilot", "Pilot", 1, 12],
                        ["budget", "Total Vina", 2, 24],
                        ["compare", "Cross-check", 0, 4],
                      ] as const
                    ).map(([k, label, min, max]) => (
                      <label key={k}>
                        {label}
                        <input
                          type="number"
                          min={min}
                          max={max}
                          value={screen[k]}
                          onChange={(e) =>
                            Screen({ ...screen, [k]: Number(e.target.value) })
                          }
                        />
                      </label>
                    ))}
                  </div>
                  <small>
                    Total Vina includes the pilot. Rigid search cross-checks the
                    highest-ranked candidates. Only scored molecules are ranked.
                  </small>
                  <div className="fields">
                    <label>
                      Max mass · Da
                      <input
                        type="number"
                        min={30}
                        max={1000}
                        value={screen.maxMW}
                        onChange={(e) =>
                          Screen({ ...screen, maxMW: Number(e.target.value) })
                        }
                      />
                    </label>
                    <label>
                      Max logP
                      <input
                        type="number"
                        min={-5}
                        max={15}
                        step={0.1}
                        value={screen.maxLogP}
                        onChange={(e) =>
                          Screen({ ...screen, maxLogP: Number(e.target.value) })
                        }
                      />
                    </label>
                  </div>
                </>
              ) : (
                <div className="choices">
                  {molecules.map((a) => (
                    <label key={a.id}>
                      <input
                        type="checkbox"
                        checked={ligands.includes(a.id)}
                        disabled={!a.ready}
                        onChange={() => M(toggle(ligands, a.id))}
                      />
                      {a.name}
                      {!a.ready && " · 2D"}
                    </label>
                  ))}
                </div>
              )}
              <div className="row">
                <b>Box center · Å</b>
                <div className="spacer" />
                <button
                  disabled={!target || busy}
                  onClick={() =>
                    act(async () => {
                      const h = await api<Region[]>(base + "/regions", {
                        protein,
                        residues,
                      });
                      if (!h.length)
                        throw Error(
                          "No enclosed cavities found. Select residues.",
                        );
                      Hits(h);
                      regionSelect(h[0]);
                    })
                  }
                >
                  <Focus />
                  {residues.length ? "Use residues" : "Find pockets"}
                </button>
              </div>
              {hits.length > 0 && (
                <div className="choices">
                  {hits.map((h, i) => (
                    <button
                      key={i}
                      className={region === h.center ? "active" : ""}
                      onClick={() => regionSelect(h)}
                    >
                      Site {i + 1}
                    </button>
                  ))}
                </div>
              )}
              <div className="fields">
                {["X", "Y", "Z"].map((a, i) => (
                  <label key={a}>
                    {a}
                    <input
                      type="number"
                      step="any"
                      value={region?.[i] ?? ""}
                      onChange={(e) => {
                        const c = [...(region || [0, 0, 0])];
                        c[i] = Number(e.target.value);
                        Center(c);
                      }}
                    />
                  </label>
                ))}
              </div>
              {target?.ref && (
                <small>
                  Default 181L center uses the experimental benzene centroid.
                  This is a known-site test.
                </small>
              )}
              <div className="fields">
                {(
                  [
                    ["size", "Edge (Å)", 8, 26],
                    ["modes", "Poses", 1, screening ? 4 : 9],
                    ["effort", "Effort", 1, 12],
                    ["seed", "Seed", 1, 2147483646],
                  ] as const
                ).map(([k, l, min, max]) => (
                  <label key={k}>
                    {l}
                    <input
                      type="number"
                      min={min}
                      max={max}
                      value={options[k]}
                      onChange={(e) =>
                        Options({ ...options, [k]: Number(e.target.value) })
                      }
                    />
                  </label>
                ))}
              </div>
              {!screening && (
                <>
                  <b>Engines</b>
                  {Object.entries(tools)
                    .filter(([, v]) => v.operation === "dock")
                    .map(([k, t]) => (
                      <label key={k} className="check">
                        <input
                          type="checkbox"
                          disabled={!t.available}
                          checked={engines.includes(k)}
                          onChange={() => Engines(toggle(engines, k))}
                        />
                        {t.name}
                        {!t.available
                          ? " · unavailable"
                          : k === "rigid"
                            ? " · experimental baseline"
                            : ""}
                      </label>
                    ))}
                  {engines.includes("afvs") && engines.includes("vina") && (
                    <small>
                      Direct and AdaptiveFlow Vina share the same scoring
                      engine.
                    </small>
                  )}
                </>
              )}
              <label>
                Preparation
                <select
                  value={options.prep}
                  onChange={(e) =>
                    Options({ ...options, prep: e.target.value })
                  }
                >
                  <option value="babel">Open Babel · add H at pH 7.4</option>
                  <option value="meeko" disabled={!tools.meeko?.available}>
                    Meeko · RDKit adds ligand H
                  </option>
                </select>
              </label>
              <small>
                Meeko uses the supplied ligand ionization state. First model,
                blank/A alternate locations, no waters, ions or cofactors. Rigid
                search uses the supplied heavy-atom geometry. No score is a
                measured affinity.
              </small>
              {screening && (
                <small>
                  AFLP generates four conformers per candidate using the
                  supplied protonation. Its embedding seed is unset. Generated
                  structures are saved for replay.
                </small>
              )}
              {invalidCampaign && libraryAsset && (
                <small role="alert">
                  Use 1–12 pilot rows, a larger total up to 24 within your
                  library, 0–4 cross-checks, up to 4 poses and 96 combined
                  effort.
                </small>
              )}
              <Button
                disabled={
                  busy ||
                  !total ||
                  !target ||
                  !region ||
                  running ||
                  invalidCampaign
                }
                onClick={submit}
              >
                <Play />
                Approve & run {screening ? "up to " : ""}
                {total} {total === 1 ? "calculation" : "calculations"}
              </Button>
            </>
          )}
          {dialog === "Account" && (
            <>
              {account?.username ? (
                <>
                  <p>Signed in as {account.username}</p>
                  <Button onClick={() => init("logout")}>Sign out</Button>
                </>
              ) : (
                <>
                  <p>
                    {account
                      ? "Private guest session. Register to retain access on other devices."
                      : "Sign in or register to open a private project."}
                  </p>
                  <input
                    autoComplete="username"
                    placeholder="Username"
                    value={login}
                    onChange={(e) => Login(e.target.value)}
                  />
                  <input
                    type="password"
                    autoComplete="current-password"
                    placeholder="Password · 12+ characters"
                    value={pass}
                    onChange={(e) => Pass(e.target.value)}
                  />
                  <Button disabled={busy} onClick={() => init("register")}>
                    Register
                  </Button>
                  <Button
                    disabled={busy}
                    variant="outline"
                    onClick={() => init("login")}
                  >
                    Sign in
                  </Button>
                </>
              )}
            </>
          )}
          {dialog === "Model library" &&
            Object.entries(tools).map(([k, v]) => (
              <details key={k}>
                <summary>
                  {v.name} · {v.available ? v.version : "Unavailable"}
                </summary>
                <p>
                  {v.execution} · {v.hardware} · {v.license}
                </p>
                <small>
                  {v.inputs} → {v.outputs}
                </small>
                <p>{v.limitations}</p>
                {v.cost && (
                  <small>
                    {v.cost} · {v.benchmarks}
                  </small>
                )}
              </details>
            ))}
          {dialog === "Benchmarks" && (
            <>
              <p>
                Measured runs in this project. Reference RMSD is available for
                the 181L benzene sample only. It accounts for ring symmetry
                without fitting the ligand. No accuracy ranking is inferred.
              </p>
              {Object.entries(tools)
                .filter(([, v]) => v.operation === "dock")
                .map(([k, v]) => {
                  const rs =
                    p?.jobs
                      .flatMap((j) => j.results)
                      .filter((r) => r.engine === k) || [];
                  return (
                    <div key={k}>
                      <b>{v.name}</b>
                      <p>
                        {rs.length
                          ? rs.filter((r) => r.error).length +
                            " failures / " +
                            rs.length +
                            " runs · " +
                            (
                              (100 * rs.filter((r) => r.error).length) /
                              rs.length
                            ).toFixed(1) +
                            "% failure rate"
                          : "No measurements"}
                      </p>
                      {rs.map((r, i) => (
                        <small key={i}>
                          {r.name} · {r.seconds.toFixed(2)} s ·{" "}
                          {r.poses[0]?.rmsd != null
                            ? r.poses[0].rmsd.toFixed(3) + " Å"
                            : "No reference RMSD"}
                        </small>
                      ))}
                    </div>
                  );
                })}
            </>
          )}
          {busy && <small>Working…</small>}
          {error && <p role="alert">{error}</p>}
        </div>
      </dialog>
    </main>
  );
}
