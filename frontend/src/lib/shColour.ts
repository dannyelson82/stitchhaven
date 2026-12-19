// StitchHaven (phase 0.5, COLOUR.md): Lab <-> sRGB / Display P3 in the browser,
// for the calibration preview, and the Display P3 drawing switch. The same
// maths as backend/app/colour.py.

export type Lab = [number, number, number];

const WHITE = [0.95047, 1.0, 1.08883] as const;
const XYZ_TO_SRGB = [
  [3.2404542, -1.5371385, -0.4985314],
  [-0.969266, 1.8760108, 0.041556],
  [0.0556434, -0.2040259, 1.0572252],
] as const;
const XYZ_TO_P3 = [
  [2.4934969, -0.9313836, -0.4027108],
  [-0.829489, 1.7626641, 0.0236247],
  [0.0358458, -0.0761724, 0.9568845],
] as const;

function labToXyz([l, a, b]: Lab): [number, number, number] {
  const fy = (l + 16) / 116;
  const fx = fy + a / 500;
  const fz = fy - b / 200;
  const g = (t: number): number =>
    t > 6 / 29 ? t ** 3 : 3 * (6 / 29) ** 2 * (t - 4 / 29);
  return [g(fx) * WHITE[0], g(fy) * WHITE[1], g(fz) * WHITE[2]];
}

function encode(c: number): number {
  const v = Math.min(1, Math.max(0, c));
  return v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055;
}

function apply(
  m: readonly (readonly number[])[],
  v: [number, number, number],
): number[] {
  return m.map(
    (row) => (row[0] ?? 0) * v[0] + (row[1] ?? 0) * v[1] + (row[2] ?? 0) * v[2],
  );
}

export function labToHex(lab: Lab): string {
  return (
    "#" +
    apply(XYZ_TO_SRGB, labToXyz(lab))
      .map((c) =>
        Math.round(encode(c) * 255)
          .toString(16)
          .padStart(2, "0"),
      )
      .join("")
  );
}

export function labToP3(lab: Lab): string {
  return apply(XYZ_TO_P3, labToXyz(lab))
    .map((c) => encode(c).toFixed(4))
    .join(" ");
}

/** The calibration screen's controls; same as `app.colour.nudge`. */
export function nudge(
  lab: Lab,
  change: { lighter?: number; warmer?: number; vivid?: number },
): Lab {
  const lighter = change.lighter ?? 0;
  const warmer = change.warmer ?? 0;
  const scale = Math.max(0, 1 + (change.vivid ?? 0) / 20);
  return [
    Math.min(100, Math.max(0, lab[0] + lighter)),
    (lab[1] + warmer * 0.3) * scale,
    (lab[2] + warmer) * scale,
  ];
}

let p3Support: boolean | null = null;

/** True on screens and browsers that can show Display P3 (iPhone, iPad, Macs). */
export function supportsP3(): boolean {
  if (p3Support === null) {
    p3Support =
      typeof window !== "undefined" &&
      typeof CSS !== "undefined" &&
      CSS.supports("color", "color(display-p3 1 0 0)") &&
      window.matchMedia?.("(color-gamut: p3)").matches === true;
  }
  return p3Support;
}

/** CSS colour: Display P3 when the screen supports it, otherwise the sRGB hex. */
export function cssColour(hex: string, p3?: string | null): string {
  return p3 && supportsP3() ? `color(display-p3 ${p3})` : hex;
}
