const radii = { H: .31, He: .28, Li: 1.28, Be: .96, B: .84, C: .76, N: .71, O: .66, F: .57, P: 1.07, S: 1.05, Cl: 1.02 };
const colors = { H: "#cde7d1", He: "#bbacec", C: "#829b91", N: "#8db8ee", O: "#ef9b91", F: "#a0dba1", S: "#e6c77e" };

export function separation(a, b) {
  return Math.hypot(a[1] - b[1], a[2] - b[2], a[3] - b[3]);
}

export function describeGeometry(molecule) {
  const { atoms, unit } = molecule;
  const count = `${atoms.length} ${atoms.length === 1 ? "atom" : "atoms"}`;
  const length = atoms.length === 2 ? separation(...atoms) : null;
  const distance = length === null ? "" : ` · ${length.toFixed(3)} ${unit === "bohr" ? "bohr" : "Å"}`;
  return count + distance;
}

export function drawGeometry(canvas, molecule) {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (!width || !height) return;

  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  if (!molecule) return;

  const { atoms, unit } = molecule;
  const points = atoms.map(([, x, y, z]) => [z * .92 + x * .39, z * .23 - x * .42 - y * .88]);
  const xs = points.map(([x]) => x);
  const ys = points.map(([, y]) => y);
  const centerX = (Math.min(...xs) + Math.max(...xs)) / 2;
  const centerY = (Math.min(...ys) + Math.max(...ys)) / 2;
  const scale = Math.min((Math.min(width, 340) - 72) / (Math.max(...xs) - Math.min(...xs) || 1),
    (height - 90) / (Math.max(...ys) - Math.min(...ys) || 1));
  const yOffset = atoms.length === 2 ? -10 : 0;
  const plot = points.map(([x, y]) => [(x - centerX) * scale + width / 2, (y - centerY) * scale + height / 2 + yOffset]);
  const atomRadius = atoms.length <= 2 ? 21 : atoms.length <= 8 ? 14 : 7;

  for (let left = 0; left < atoms.length; left++) {
    for (let right = left + 1; right < atoms.length; right++) {
      const threshold = (radii[atoms[left][0]] ?? .9) + (radii[atoms[right][0]] ?? .9) + .45;
      const distance = separation(atoms[left], atoms[right]) * (unit === "bohr" ? .529177 : 1);
      if (distance <= threshold) {
        const [x1, y1] = plot[left];
        const [x2, y2] = plot[right];
        line(ctx, x1, y1, x2, y2, "#283c31", 10);
        line(ctx, x1, y1, x2, y2, "#86b79a", 2);
      }
    }
  }

  if (atoms.length === 2 && Math.abs(plot[0][0] - plot[1][0]) > 82) {
    const [left, right] = [...plot].sort((a, b) => a[0] - b[0]);
    const guideY = Math.max(left[1], right[1]) + 36;
    line(ctx, left[0], left[1] + atomRadius, left[0], guideY + 4, "#698475");
    line(ctx, right[0], right[1] + atomRadius, right[0], guideY + 4, "#698475");
    ctx.setLineDash([3, 4]);
    line(ctx, left[0], guideY, right[0], guideY, "#698475");
    ctx.setLineDash([]);
    ctx.font = "11px monospace";
    ctx.textAlign = "center";
    ctx.fillStyle = "#b4c7ba";
    const length = separation(...atoms);
    ctx.fillText(`${length.toFixed(3)} ${unit === "bohr" ? "bohr" : "Å"}`, width / 2, guideY + 17);
  }

  plot.forEach(([x, y], index) => {
    const symbol = atoms[index][0];
    const color = colors[symbol] ?? "#b8cdbf";
    ctx.beginPath();
    ctx.arc(x, y, atomRadius + 5, 0, Math.PI * 2);
    ctx.fillStyle = color + "24";
    ctx.fill();
    ctx.beginPath();
    ctx.arc(x, y, atomRadius, 0, Math.PI * 2);
    ctx.fillStyle = "#1a2921";
    ctx.fill();
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.4;
    ctx.stroke();
    if (atoms.length <= 20) {
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.font = `600 ${atoms.length <= 2 ? 15 : atoms.length <= 8 ? 11 : 8}px monospace`;
      ctx.fillStyle = color;
      ctx.fillText(symbol, x, y + 1);
    }
  });

  const baseX = 26;
  const baseY = height - 24;
  line(ctx, baseX, baseY, baseX, baseY - 19, "#698475");
  line(ctx, baseX, baseY, baseX + 21, baseY + 5, "#698475");
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = "10px monospace";
  ctx.fillStyle = "#a9beb0";
  ctx.fillText("y", baseX, baseY - 25);
  ctx.fillText("z", baseX + 28, baseY + 7);
}

function line(ctx, x1, y1, x2, y2, color, width = 1) {
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.stroke();
}
