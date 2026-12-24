/**
 * 下に敷く地図を、いつ替えるか（WEB-06）。**判断だけ**で、地図には触らない。
 *
 *   * 地図そのものが読めなければ、すぐ替える。1 枚ずつの取りこぼしは、続いたときだけ替える
 *   * **替えている間に遅れて届いた、前の地図の失敗は数えない**（1 度に 4 枚ぶん届くので、数えると
 *     予備まで捨ててしまう）
 *   * **端末の通信が切れているだけなら、替えない**（相手のせいではない。つながれば読み直す）
 */
import type { BaseMapId } from "./base-map";
import { GSI_SOURCE_ID } from "./base-map";

/** 1 枚ずつの失敗が、これだけ続いたら替える。 */
export const ERRORS_BEFORE_SWAP = 3;

export type MapTrouble = {
  /** 失敗した材料。見た目（style）そのものの失敗なら null。 */
  readonly source_id: string | null;
  /** 1 枚ぶんの失敗か（材料ぜんぶが読めないのではなく）。 */
  readonly is_tile: boolean;
};

export type BaseMapSwitch = {
  /** いま敷いている地図。両方だめなら null（無地）。 */
  readonly current: () => BaseMapId | null;
  /** **替えるなら、次の地図**（どちらもだめなら null）。替えないなら undefined。 */
  readonly onTrouble: (trouble: MapTrouble, is_online: boolean) => BaseMapId | null | undefined;
  readonly onStyleLoaded: () => void;
  readonly onDrawn: () => void;
  /** はじめの地図からやり直す（通信が戻ったとき）。 */
  readonly restart: () => BaseMapId | null;
};

const ownerOf = (source_id: string): BaseMapId =>
  source_id === GSI_SOURCE_ID ? "gsi" : "openfreemap";

export const createBaseMapSwitch = (order: readonly BaseMapId[]): BaseMapSwitch => {
  const held = { index: 0, errors: 0, has_style: false };
  const current = (): BaseMapId | null => order[held.index] ?? null;
  const moveTo = (index: number): BaseMapId | null => {
    Object.assign(held, { index, errors: 0, has_style: false });
    return current();
  };

  /** いまの地図の失敗か。見た目の失敗は、読み終わる前だけ数える（印の絵が無いだけなら構わない）。 */
  const isOurs = ({ source_id }: MapTrouble): boolean =>
    source_id === null ? !held.has_style : ownerOf(source_id) === current();

  const onTrouble: BaseMapSwitch["onTrouble"] = (trouble, is_online) => {
    if (current() === null || !is_online || !isOurs(trouble)) return undefined;
    held.errors += 1;
    const isBroken = !trouble.is_tile || held.errors >= ERRORS_BEFORE_SWAP;
    return isBroken ? moveTo(held.index + 1) : undefined;
  };

  return {
    current,
    onTrouble,
    onStyleLoaded: () => {
      held.has_style = true;
    },
    onDrawn: () => {
      held.errors = 0;
    },
    restart: () => moveTo(0),
  };
};
