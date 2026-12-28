"use client";
import { useCallback, useState } from "react";
import type { LngLat } from "@/lib/map/position";
import type { UiCopy } from "@/lib/map/ui-copy";

const OPTIONS: PositionOptions = { enableHighAccuracy: true, timeout: 10_000, maximumAge: 30_000 };

type Params = {
  readonly ui: UiCopy;
  readonly onFound: (here: LngLat) => void;
  readonly onFail: (text: string) => void;
};

/**
 * 現在地。**ボタンを押したときだけ、ブラウザに聞く。** 座標はこの画面の中だけで使い、サーバーにも
 * URL にも出さない（送るのは、地図の範囲を 0.01 度に丸めたものだけ）。
 */
export const useLocate = ({ ui, onFound, onFail }: Params) => {
  const [here, setHere] = useState<LngLat | null>(null);
  const locate = useCallback(() => {
    const found = ({ coords }: GeolocationPosition): void => {
      const place = { lon: coords.longitude, lat: coords.latitude };
      setHere(place);
      onFound(place);
    };
    const failed = (error: GeolocationPositionError): void =>
      onFail(error.code === error.PERMISSION_DENIED ? ui.locate_denied : ui.locate_failed);
    if (!("geolocation" in navigator)) onFail(ui.locate_failed);
    else navigator.geolocation.getCurrentPosition(found, failed, OPTIONS);
  }, [ui, onFound, onFail]);
  return { here, locate };
};
