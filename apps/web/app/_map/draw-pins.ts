/**
 * ピンの絵を描く（`<canvas>`）。色と大きさの決まりは `lib/map/pin-images.ts`。
 *
 * **丸と数字を 1 枚の絵にする。** 別々に重ねると、ピンどうしが重なったときに、隣の数字が
 * 自分の丸の上に出る。
 */
import type { PinColor } from "@/lib/map/pin-images";

export type PinImage = { readonly data: ImageData; readonly pixelRatio: number };

export type PinShape = {
  readonly label: string;
  readonly color: PinColor;
  readonly radius: number;
  readonly font_size: number;
  /** 選んでいるピンの、濃い縁。 */
  readonly is_selected?: boolean;
};

const RING = 2;
const SELECTED_RING = 3.5;
const SHADOW = 2.5;
const SELECTED_COLOR = "#17212b";
const FONT = '-apple-system, "SF Pro Rounded", "Helvetica Neue", "Roboto", "Noto Sans", sans-serif';

/** 端末の画素の細かさ（3 倍まで。それより細かくしても見分けがつかない）。 */
const pixelRatio = (): number => Math.min(3, Math.max(2, Math.ceil(window.devicePixelRatio)));

const drawDisc = (
  context: CanvasRenderingContext2D,
  center: number,
  radius: number,
  fill: string,
): void => {
  context.beginPath();
  context.arc(center, center, radius, 0, Math.PI * 2);
  context.fillStyle = fill;
  context.fill();
};

const drawLabel = (context: CanvasRenderingContext2D, center: number, shape: PinShape): void => {
  context.font = `700 ${shape.font_size}px ${FONT}`;
  context.textAlign = "center";
  context.textBaseline = "alphabetic";
  context.fillStyle = shape.color.ink;
  const size = context.measureText(shape.label);
  // 字の高さの真ん中を、丸の真ん中に合わせる（端末の書体ごとに、並びの基準がずれる）
  const lift = (size.actualBoundingBoxAscent - size.actualBoundingBoxDescent) / 2;
  context.fillText(shape.label, center, center + lift);
};

export const drawPin = (shape: PinShape): PinImage | null => {
  const ratio = pixelRatio();
  const ring = shape.is_selected === true ? SELECTED_RING : RING;
  const center = shape.radius + ring + SHADOW;
  const canvas = document.createElement("canvas");
  const pixels = Math.ceil(center * 2 * ratio);
  canvas.width = pixels;
  canvas.height = pixels;
  const context = canvas.getContext("2d");
  if (context === null) return null;
  context.scale(ratio, ratio);
  context.shadowColor = "rgba(20, 30, 40, 0.35)";
  context.shadowBlur = SHADOW * ratio;
  drawDisc(
    context,
    center,
    shape.radius + ring,
    shape.is_selected === true ? SELECTED_COLOR : "#fff",
  );
  context.shadowColor = "transparent";
  drawDisc(context, center, shape.radius, shape.color.fill);
  if (shape.label !== "") drawLabel(context, center, shape);
  return { data: context.getImageData(0, 0, pixels, pixels), pixelRatio: ratio };
};
