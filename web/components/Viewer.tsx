"use client";
import { useEffect, useRef, useState } from "react";
import Script from "next/script";
import { Focus, Ruler, RotateCcw, Plus, Minus } from "lucide-react";
import type { PluginContext } from "molstar/lib/mol-plugin/context";
import type { lib } from "molstar/lib/apps/viewer/lib";
declare global {
  interface Window {
    molstar: { lib: typeof lib };
  }
}
type Props = {
  base: string;
  protein?: string;
  poses: string[];
  dark: boolean;
  region?: number[];
  marks: string[];
  select: (s: string) => void;
  label: string;
  focus?: boolean;
};
export default function Viewer(props: Props) {
  const box = useRef<HTMLDivElement>(null),
    canvas = useRef<HTMLCanvasElement>(null);
  const [ready, setReady] = useState(false),
    [plugin, setPlugin] = useState<PluginContext>(),
    [mode, setMode] = useState("cartoon");
  const [measure, setMeasure] = useState(false),
    [note, setNote] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const latest = useRef({ ...props, measure });
  latest.current = { ...props, measure };
  const pts = useRef<number[][]>([]),
    queue = useRef(Promise.resolve());
  useEffect(() => {
    if (!ready) return;
    const { plugin: lib, structure: S } = window.molstar.lib;
    const spec = lib.DefaultPluginSpec();
    spec.config = [
      ...(spec.config || []),
      [lib.PluginConfig.General.AllowMajorPerformanceCaveat, true],
    ];
    const p = new lib.PluginContext(spec);
    let gone = false;
    const observer = new ResizeObserver(() => {
      if (p.canvas3d) p.handleResize();
    });
    async function init() {
      await p.init();
      if (gone) return;
      if (!(await p.initViewerAsync(canvas.current!, box.current!)))
        throw Error(
          "Mol* needs WebGL. Enable hardware acceleration and reload.",
        );
      if (gone) return;
      p.canvas3d!.setProps({
        transparentBackground: true,
        camera: { helper: { axes: { name: "off", params: {} } } },
        renderer: { ambientIntensity: 0.58 },
      });
      observer.observe(box.current!);
      p.behaviors.interaction.click.subscribe(({ current }) => {
        let loci = current.loci;
        if (loci.kind === "bond-loci")
          loci = S.Bond.toStructureElementLoci(loci);
        if (!S.StructureElement.Loci.is(loci)) return;
        const loc = S.StructureElement.Loci.getFirstLocation(loci);
        if (!loc) return;
        const { atom: a, residue: r, chain: c } = S.StructureProperties;
        const id =
          (c.auth_asym_id(loc) || "_") +
          ":" +
          r.auth_comp_id(loc) +
          r.auth_seq_id(loc) +
          r.pdbx_PDB_ins_code(loc);
        if (latest.current.measure) {
          const point = [a.x(loc), a.y(loc), a.z(loc)];
          if (!pts.current.length) {
            pts.current.push(point);
            setNote(id + " " + a.label_atom_id(loc) + " · select another atom");
          } else {
            const first = pts.current.pop()!;
            setNote(
              Math.hypot(...point.map((v, i) => v - first[i])).toFixed(2) +
                " Å · atom distance",
            );
          }
        } else if (r.group_PDB(loc) === "ATOM") latest.current.select(id);
      });
      setPlugin(p);
    }
    init().catch((e) => setError(String(e)));
    return () => {
      gone = true;
      observer.disconnect();
      p.dispose();
    };
  }, [ready]);
  const key = JSON.stringify([
    props.focus,
    props.base,
    props.protein,
    props.poses,
    props.dark,
    props.marks,
    mode,
  ]);
  useEffect(() => {
    if (!plugin) return;
    let stale = false;
    const p = plugin;
    const render = async () => {
      if (stale) return;
      setBusy(true);
      setError("");
      pts.current = [];
      setNote("");
      const b = p.builders.structure;
      const coords = async (sha: string) => {
        const r = await fetch(props.base + "/files/" + sha);
        if (!r.ok) throw Error("Unable to load structure");
        return r.text();
      };
      async function show(
        data: string,
        format: "pdb" | "sdf",
        type: "cartoon" | "ball-and-stick" | "molecular-surface",
        value: number,
        alpha = 1,
        sizeFactor = 0.22,
      ) {
        const raw = await p.builders.data.rawData({ data });
        const tr = await b.parseTrajectory(raw, format);
        const model = await b.createModel(tr);
        const st = await b.createStructure(model, {
          name: "model",
          params: {},
        });
        await b.representation.addRepresentation(st, {
          type,
          typeParams: { alpha, sizeFactor, quality: "high" },
          color: "uniform",
          colorParams: { value: value as never },
        });
      }
      const pdb = props.protein ? await coords(props.protein) : "";
      const ligands = await Promise.all(props.poses.map(coords));
      if (stale) return;
      await p.clear();
      if (pdb) {
        const lines = pdb.split("ENDMDL")[0].split("\n");
        const atoms = lines.filter(
          (l) => l.startsWith("ATOM  ") && " A".includes(l[16]),
        );
        const body = [
          ...lines.filter((l) => /^(HEADER|HELIX |SHEET )/.test(l)),
          ...atoms,
          "END",
        ].join("\n");
        await show(
          body,
          "pdb",
          mode as "cartoon",
          props.dark ? 0xe4e4e4 : 0xb1b1b1,
          props.focus
            ? 0.3
            : mode === "molecular-surface" && ligands.length
              ? 0.5
              : 1,
          mode === "cartoon" ? 0.24 : 0.16,
        );
        const marks = atoms.filter((l) =>
          props.marks.includes(
            (l[21].trim() || "_") +
              ":" +
              l.slice(17, 20).trim() +
              l.slice(22, 27).trim(),
          ),
        );
        if (marks.length)
          await show(
            marks.join("\n") + "\nEND",
            "pdb",
            "ball-and-stick",
            props.dark ? 0x888888 : 0x494949,
            1,
            0.24,
          );
      }
      for (const [i, data] of ligands.entries())
        await show(
          data,
          "sdf",
          "ball-and-stick",
          i ? 0x8c8c8c : props.dark ? 0xffffff : 0x161616,
          1,
          0.37,
        );
      if (!stale) {
        if (props.focus && props.region)
          p.managers.camera.focusSphere(
            { center: props.region as never, radius: 7 },
            { durationMs: 0 },
          );
        else p.managers.camera.reset(undefined, 0);
      }
    };
    queue.current = queue.current
      .then(render)
      .catch((e) => {
        if (!stale) setError(String(e));
      })
      .finally(() => {
        if (!stale) setBusy(false);
      });
    return () => {
      stale = true;
    };
  }, [plugin, key]);
  function zoom(mult: number) {
    const cam = plugin?.canvas3d?.camera;
    if (!cam) return;
    const { target, position } = cam.state;
    const v = window.molstar.lib.math.LinearAlgebra.Vec3;
    cam.setState(
      {
        position: v.scaleAndAdd(
          v(),
          target,
          v.sub(v(), position, target),
          mult,
        ),
      },
      160,
    );
  }
  return (
    <div className="scene">
      <Script
        src="/vendor/molstar.js"
        onReady={() => setReady(true)}
        onError={() => setError("Could not load local Mol* bundle")}
      />
      <div ref={box} className="canvas">
        <canvas
          ref={canvas}
          aria-label="Interactive Mol* structure"
          data-loaded={!!plugin && !busy && !error}
        />
      </div>
      <div className="sceneInfo">
        {props.label}
        <small>
          {busy ? "Rendering…" : note || "Drag to rotate · Shift + drag to pan"}
        </small>
      </div>
      {error && <div className="error">{error}</div>}
      <div className="tools">
        {[
          [
            Focus,
            "Focus binding site",
            () =>
              props.region &&
              plugin?.managers.camera.focusSphere(
                { center: props.region as never, radius: 7 },
                { durationMs: 320 },
              ),
          ],
          [
            Ruler,
            "Measure distance",
            () => {
              pts.current = [];
              setNote(measure ? "" : "Select two atoms");
              setMeasure(!measure);
            },
          ],
          [RotateCcw, "Reset camera", () => plugin?.managers.camera.reset()],
          [Plus, "Zoom in", () => zoom(0.8)],
          [Minus, "Zoom out", () => zoom(1.25)],
        ].map(([I, t, fn]: any) => (
          <button
            key={t}
            disabled={I === Focus && !props.region}
            className={I === Ruler && measure ? "active" : ""}
            title={t}
            aria-label={t}
            onClick={fn}
          >
            <I />
          </button>
        ))}
      </div>
      {props.protein && (
        <div className="modes">
          {Object.entries({
            cartoon: "Cartoon",
            "ball-and-stick": "Ball & stick",
            "molecular-surface": "Surface",
          }).map(([k, v]) => (
            <button
              key={k}
              onClick={() => setMode(k)}
              className={mode === k ? "active" : ""}
            >
              {v}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
